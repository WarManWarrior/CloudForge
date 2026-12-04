"""Unit tests for pod discovery and PodCreated -> PodReady measurement."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from cloudforge.k8s.pods import list_ready_pods, wait_for_new_pod_ready


def _pod(name: str, created: datetime, ready: datetime, ip: str, *, is_ready: bool = True):
    return SimpleNamespace(
        metadata=SimpleNamespace(name=name, creation_timestamp=created),
        status=SimpleNamespace(
            pod_ip=ip,
            conditions=[
                SimpleNamespace(
                    type="Ready",
                    status="True" if is_ready else "False",
                    last_transition_time=ready,
                )
            ],
        ),
    )


class _Core:
    def __init__(self, pods):
        self.pods = pods

    def list_namespaced_pod(self, namespace, label_selector=None):
        assert namespace == "ns"
        return SimpleNamespace(items=self.pods)


def test_ready_pods_excludes_unready_and_missing_ip() -> None:
    now = datetime.now(UTC)
    core = _Core(
        [
            _pod("a", now, now, "10.0.0.1"),
            _pod("b", now, now, "10.0.0.2", is_ready=False),
            _pod("c", now, now, ""),
        ]
    )
    pods = list_ready_pods(core, "ns", "app=x")
    assert [(pod.name, pod.ip) for pod in pods] == [("a", "10.0.0.1")]


def test_new_pod_boot_uses_server_timestamps() -> None:
    since = datetime.now(UTC)
    old_created = since - timedelta(seconds=30)
    old_ready = old_created + timedelta(seconds=5)
    new_created = since + timedelta(seconds=1)
    new_ready = new_created + timedelta(seconds=4)
    core = _Core(
        [
            _pod("old", old_created, old_ready, "10.0.0.1"),
            _pod("new", new_created, new_ready, "10.0.0.2"),
        ]
    )
    result = wait_for_new_pod_ready(
        core, "ns", "app=x", since=since, timeout_seconds=1.0, poll_seconds=0.01
    )
    assert result.pod_name == "new"
    assert result.seconds == 4.0
    assert result.created_at == new_created
    assert result.ready_at == new_ready
