"""Unit tests for the 2-tick warmup Holt controller and first-binding replica rule."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from cloudforge.autoscaler.holt import step_holt_controller
from cloudforge.autoscaler.k8s_scaler import KubernetesReplicaScaler
from cloudforge.contracts.models import (
    AutoscalerConfig,
    RuntimeAutoscalerState,
    TelemetryWindow,
)


def _base_state(
    c_max_cpu: float = 1.0,
    c_max_mem: int = 100_000_000,
    delta_t_boot: float = 15.0,
) -> RuntimeAutoscalerState:
    return RuntimeAutoscalerState(
        tick=0,
        delta_t_boot_seconds=delta_t_boot,
        c_max_cpu_cores=c_max_cpu,
        c_max_mem_bytes=c_max_mem,
        current_replicas=1,
        last_scale_timestamp=0.0,
    )


def test_two_tick_warmup_and_explicit_trend_init() -> None:
    cfg = AutoscalerConfig(tau_seconds=5.0, alpha=0.4, beta=0.2)
    w_cpu = {"r1": 0.01}
    w_mem = {"r1": 1000.0}
    s = _base_state()

    s, d1 = step_holt_controller(
        s, TelemetryWindow(window_start_ts=0.0, tau_seconds=5.0, route_rates_rps={"r1": 10.0}),
        w_cpu, w_mem, cfg, now_ts=5.0,
    )
    assert d1.tick == 1 and d1.action == "warmup"
    assert s.l_cpu == pytest.approx(0.10) and s.b_cpu == pytest.approx(0.0)

    s, d2 = step_holt_controller(
        s, TelemetryWindow(window_start_ts=5.0, tau_seconds=5.0, route_rates_rps={"r1": 30.0}),
        w_cpu, w_mem, cfg, now_ts=10.0,
    )
    assert d2.tick == 2 and d2.action == "warmup"
    assert s.l_cpu == pytest.approx(0.30)
    assert s.b_cpu == pytest.approx(0.20)  # explicit L(2) - L(1)

    s, d3 = step_holt_controller(
        s, TelemetryWindow(window_start_ts=10.0, tau_seconds=5.0, route_rates_rps={"r1": 50.0}),
        w_cpu, w_mem, cfg, now_ts=15.0,
    )
    assert d3.tick == 3 and d3.action == "scale_up"
    assert d3.desired_replicas > 1


def test_cpu_vs_memory_first_binding_and_cooldown() -> None:
    cfg = AutoscalerConfig(tau_seconds=5.0, scale_down_cooldown_seconds=60.0)
    w_cpu = {"cpu_heavy": 0.05, "mem_heavy": 0.001}
    w_mem = {"cpu_heavy": 1_000.0, "mem_heavy": 1_000_000.0}
    s = RuntimeAutoscalerState(
        tick=2,
        l_cpu=1.5,
        b_cpu=0.0,
        l_mem=10_000_000.0,
        b_mem=0.0,
        delta_t_boot_seconds=10.0,
        c_max_cpu_cores=1.0,
        c_max_mem_bytes=10_000_000,
        current_replicas=1,
        last_scale_timestamp=0.0,
    )

    # Memory-bound burst: 100 rps * 1MB = 100MB >> 10MB * 0.75
    s, d_mem = step_holt_controller(
        s,
        TelemetryWindow(
            window_start_ts=10.0, tau_seconds=5.0, route_rates_rps={"mem_heavy": 100.0}
        ),
        w_cpu, w_mem, cfg, now_ts=15.0,
    )
    assert d_mem.binding_resource == "mem"
    assert d_mem.action == "scale_up"
    high_replicas = d_mem.desired_replicas

    # Immediate drop -> suppressed by 60s cooldown
    s, d_hold = step_holt_controller(
        s,
        TelemetryWindow(window_start_ts=15.0, tau_seconds=5.0, route_rates_rps={"cpu_heavy": 1.0}),
        w_cpu, w_mem, cfg, now_ts=30.0,
    )
    assert d_hold.cooldown_active is True
    assert d_hold.action == "hold"
    assert d_hold.desired_replicas == high_replicas

    # After 60s cooldown -> scale_down executes
    s, d_down = step_holt_controller(
        s,
        TelemetryWindow(window_start_ts=75.0, tau_seconds=5.0, route_rates_rps={"cpu_heavy": 1.0}),
        w_cpu, w_mem, cfg, now_ts=80.0,
    )
    assert d_down.cooldown_active is False
    assert d_down.action == "scale_down"
    assert d_down.desired_replicas < high_replicas


def test_scenario2_route_mix_shift_at_constant_total_rps() -> None:
    cfg = AutoscalerConfig(tau_seconds=5.0)
    w_cpu = {"light": 0.0005, "heavy": 0.01}
    w_mem = {"light": 500.0, "heavy": 5000.0}
    s = RuntimeAutoscalerState(
        tick=2,
        l_cpu=0.1,
        b_cpu=0.0,
        l_mem=100_000.0,
        b_mem=0.0,
        delta_t_boot_seconds=15.0,
        c_max_cpu_cores=1.0,
        c_max_mem_bytes=50_000_000,
        current_replicas=1,
        last_scale_timestamp=0.0,
    )

    # Constant 200 RPS, shifting from 90% light -> 80% heavy
    s, d_shift = step_holt_controller(
        s,
        TelemetryWindow(
            window_start_ts=10.0,
            tau_seconds=5.0,
            route_rates_rps={"light": 40.0, "heavy": 160.0},
        ),
        w_cpu, w_mem, cfg, now_ts=15.0,
    )
    assert d_shift.binding_resource == "cpu"
    assert d_shift.action == "scale_up"
    assert d_shift.desired_replicas >= 2


def test_non_positive_capacity_rejected_and_k8s_scaler_mock() -> None:
    with pytest.raises(ValueError, match="greater than 0"):
        _ = RuntimeAutoscalerState(
            delta_t_boot_seconds=5.0,
            c_max_cpu_cores=0.0,
            c_max_mem_bytes=100,
            current_replicas=1,
        )

    mock_api = MagicMock()
    scaler = KubernetesReplicaScaler(apps_v1_api=mock_api)
    scaler.scale("prod", "cloudforge-api", 4)
    mock_api.patch_namespaced_deployment_scale.assert_called_once_with(
        name="cloudforge-api",
        namespace="prod",
        body={"spec": {"replicas": 4}},
    )
