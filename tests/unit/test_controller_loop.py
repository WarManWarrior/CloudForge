"""Unit tests for the in-cluster controller loop (no Kubernetes)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from cloudforge.controller.loop import Controller, ControllerConfig
from cloudforge.k8s.pods import BootMeasurement


class _Apps:
    def __init__(self) -> None:
        self.replicas = 1
        self.patches: list[int] = []

    def read_namespaced_deployment(self, name, namespace):
        return SimpleNamespace(spec=SimpleNamespace(replicas=self.replicas))

    def patch_namespaced_deployment_scale(self, name, namespace, body):
        self.replicas = body["spec"]["replicas"]
        self.patches.append(self.replicas)


class _Core:
    def list_namespaced_pod(self, namespace, label_selector=None):
        now = datetime.now(UTC)
        pod = SimpleNamespace(
            metadata=SimpleNamespace(name="gateb-fastapi-1", creation_timestamp=now),
            status=SimpleNamespace(
                pod_ip="10.0.0.10",
                conditions=[
                    SimpleNamespace(
                        type="Ready",
                        status="True",
                        last_transition_time=now,
                    )
                ],
            ),
        )
        return SimpleNamespace(items=[pod])


def _config() -> ControllerConfig:
    return ControllerConfig(
        namespace="cloudforge-gateb",
        deployment="gateb-fastapi",
        label_selector="app=gateb-fastapi",
        c_max_cpu_cores=1.5,
        c_max_mem_bytes=268_435_456,
        delta_t_boot_seconds=10.0,
        w_cpu_cal={"fastapi:GET:/pbkdf2": 0.0036},
        w_mem_cal={"fastapi:GET:/pbkdf2": 1800.0},
    )


def test_tick_scales_up_and_updates_boot_ewma(monkeypatch) -> None:
    apps = _Apps()
    controller = Controller(_config(), core_api=_Core(), apps_api=apps)
    state = {"count": 0, "usage": 0}

    def scrape(ip: str) -> str:
        state["count"] += 2500
        state["usage"] += 5_000_000
        return (
            "cloudforge_route_requests_total"
            f'{{framework="fastapi",method="GET",route="/pbkdf2"}} {state["count"]}\n'
            f"cloudforge_pod_cpu_usage_usec {state['usage']}\n"
            "cloudforge_pod_memory_working_set_bytes 104857600\n"
            "cloudforge_pod_cpu_quota_cores 2.0\n"
            "cloudforge_pod_memory_limit_bytes 536870912\n"
        )

    controller._scrape = scrape  # type: ignore[method-assign]
    controller._fanout_admission = lambda **kwargs: None  # type: ignore[method-assign]

    now = datetime.now(UTC)
    monkeypatch.setattr(
        "cloudforge.controller.loop.wait_for_new_pod_ready",
        lambda *args, **kwargs: BootMeasurement(
            pod_name="gateb-fastapi-2",
            created_at=now,
            ready_at=now + timedelta(seconds=2),
            seconds=2.0,
        ),
    )

    for _ in range(3):
        controller.previous_time = time.monotonic() - 5.0
        controller.tick()

    assert apps.patches and apps.patches[0] >= 2
    assert controller.state.current_replicas == apps.patches[0]
    assert controller.state.c_max_cpu_cores > 1.5
    assert controller.state.delta_t_boot_seconds < 10.0
    assert controller.ticks == 3
