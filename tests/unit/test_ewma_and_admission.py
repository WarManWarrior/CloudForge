"""Unit tests for Stage 4b Online EWMA and boot-window ConcurrencyAdmissionController."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from flask import Flask

from cloudforge.autoscaler.admission import (
    ConcurrencyAdmissionController,
    compute_concurrency_cap,
)
from cloudforge.autoscaler.ewma import update_boot_latency_ewma, update_capacity_ewma
from cloudforge.contracts.models import PodObservation, RuntimeAutoscalerState
from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.wsgi import install_flask_telemetry


def test_boot_latency_and_capacity_ewma_node_b_to_node_a_transfer() -> None:
    # Calibrated on constrained Node B: slow boot (30s), lower CPU/mem capacity
    state = RuntimeAutoscalerState(
        delta_t_boot_seconds=30.0,
        c_max_cpu_cores=0.8,
        c_max_mem_bytes=100_000_000,
        current_replicas=2,
    )

    # Deployed on faster Node A: observed boot 12s, observed higher capacity (1.6 cores)
    for _ in range(5):
        state = update_boot_latency_ewma(state, observed_boot_seconds=12.0, gamma_boot=0.2)
        state = update_capacity_ewma(
            state,
            [
                PodObservation(
                    pod_name="p1",
                    cpu_usage_cores=0.80,
                    cpu_utilization=0.50,  # C_obs = 1.60 cores
                    mem_working_set_bytes=80_000_000,
                    mem_utilization=0.50,  # C_obs = 160 MB
                ),
                PodObservation(
                    pod_name="p2",
                    cpu_usage_cores=0.02,
                    cpu_utilization=0.05,  # near-idle < 0.15, ignored!
                    mem_working_set_bytes=10_000_000,
                    mem_utilization=0.05,
                ),
            ],
            gamma_cap=0.1,
        )

    assert state.delta_t_boot_seconds < 20.0
    assert state.c_max_cpu_cores > 1.10
    assert state.c_max_mem_bytes > 120_000_000

    with pytest.raises(ValueError, match="Non-positive"):
        update_capacity_ewma(
            state,
            [
                PodObservation(
                    pod_name="bad",
                    cpu_usage_cores=0.0,
                    cpu_utilization=0.50,
                    mem_working_set_bytes=1000,
                    mem_utilization=0.50,
                )
            ],
        )


def test_q33_concurrency_cap_and_exemptions() -> None:
    cap = compute_concurrency_cap(
        active_replicas=2,
        c_max_cpu_cores=1.0,
        cpu_seconds_per_request=0.01,
        service_time_seconds=0.05,
    )
    # w_cpu_rate = 0.01 / 0.05 = 0.2 cores/req => (2 * 1.0) / 0.2 = 10
    assert cap == 10

    ctrl = ConcurrencyAdmissionController(
        active_replicas=1,
        c_max_cpu_cores=0.1,
        cpu_seconds_per_request=0.005,
        service_time_seconds=0.05,
        boot_window_active=True,
    )
    assert ctrl.status().concurrency_cap == 1
    assert ctrl.try_acquire("fastapi:GET:/work") is True
    assert ctrl.try_acquire("fastapi:GET:/work") is False
    # Health probes & /metrics are always exempt during boot window
    assert ctrl.try_acquire("fastapi:GET:/health") is True
    assert ctrl.try_acquire("fastapi:GET:/healthz") is True
    assert ctrl.try_acquire("fastapi:GET:/metrics") is True
    ctrl.release("fastapi:GET:/work")
    assert ctrl.try_acquire("fastapi:GET:/work") is True


def test_asgi_and_wsgi_leak_free_release_and_health_exemption() -> None:
    ctrl = ConcurrencyAdmissionController(
        active_replicas=1,
        c_max_cpu_cores=0.1,
        cpu_seconds_per_request=0.005,
        service_time_seconds=0.05,
        boot_window_active=True,
    )
    app = FastAPI()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/fail")
    def fail_route() -> None:
        raise RuntimeError("boom")

    client = TestClient(
        CloudForgeASGIMiddleware(
            app,
            admission_checker=ctrl.try_acquire,
            admission_releaser=ctrl.release,
        ),
        raise_server_exceptions=False,
    )
    assert client.get("/healthz").status_code == 200
    assert client.get("/fail").status_code == 500
    # Even after unhandled 500, slot must be released!
    assert ctrl.status().active_in_flight == 0

    flask_app = Flask(__name__)

    @flask_app.route("/health")
    def flask_health() -> dict[str, str]:
        return {"status": "ok"}

    @flask_app.route("/work")
    def flask_work() -> dict[str, str]:
        return {"ok": "yes"}

    f_ctrl = ConcurrencyAdmissionController(
        active_replicas=1,
        c_max_cpu_cores=0.1,
        cpu_seconds_per_request=0.005,
        service_time_seconds=0.05,
        boot_window_active=True,
    )
    install_flask_telemetry(
        flask_app,
        admission_checker=f_ctrl.try_acquire,
        admission_releaser=f_ctrl.release,
    )
    f_client = flask_app.test_client()
    assert f_client.get("/health").status_code == 200
    assert f_client.get("/work").status_code == 200
    assert f_ctrl.status().active_in_flight == 0
