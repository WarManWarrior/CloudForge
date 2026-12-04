"""Kubernetes pod discovery and true PodCreated -> PodReady boot timing."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from kubernetes import client


@dataclass(frozen=True)
class ReadyPod:
    name: str
    ip: str


@dataclass(frozen=True)
class BootMeasurement:
    pod_name: str
    created_at: datetime
    ready_at: datetime
    seconds: float


def _is_ready(pod: client.V1Pod) -> bool:
    for condition in pod.status.conditions or []:
        if condition.type == "Ready" and condition.status == "True":
            return True
    return False


def _ready_at(pod: client.V1Pod) -> datetime | None:
    for condition in pod.status.conditions or []:
        if condition.type == "Ready" and condition.status == "True":
            return condition.last_transition_time
    return None


def list_ready_pods(
    core_api: client.CoreV1Api,
    namespace: str,
    label_selector: str,
) -> list[ReadyPod]:
    """Return Ready pods with an IP address for direct per-pod scraping."""
    pods = core_api.list_namespaced_pod(namespace, label_selector=label_selector).items
    ready: list[ReadyPod] = []
    for pod in pods:
        if not _is_ready(pod) or not pod.status.pod_ip:
            continue
        ready.append(ReadyPod(name=pod.metadata.name, ip=pod.status.pod_ip))
    return ready


def wait_for_new_pod_ready(
    core_api: client.CoreV1Api,
    namespace: str,
    label_selector: str,
    *,
    since: datetime,
    timeout_seconds: float = 120.0,
    poll_seconds: float = 0.5,
) -> BootMeasurement:
    """Wait for a pod created at/after `since` to become Ready and measure boot.

    Uses server-side ``creationTimestamp`` and the Ready condition's
    ``lastTransitionTime``, so client polling cadence does not inflate the
    measurement. Callers must pre-import the image so image-pull time is not
    included.
    """
    deadline = time.monotonic() + timeout_seconds
    threshold = since - timedelta(seconds=1.0)
    while time.monotonic() < deadline:
        pods = core_api.list_namespaced_pod(
            namespace, label_selector=label_selector
        ).items
        candidates = [
            pod
            for pod in pods
            if pod.metadata.creation_timestamp is not None
            and pod.metadata.creation_timestamp >= threshold
        ]
        candidates.sort(key=lambda pod: pod.metadata.creation_timestamp)
        for pod in candidates:
            ready_at = _ready_at(pod)
            if ready_at is None:
                continue
            created_at = pod.metadata.creation_timestamp
            seconds = max(0.0, (ready_at - created_at).total_seconds())
            return BootMeasurement(
                pod_name=pod.metadata.name,
                created_at=created_at,
                ready_at=ready_at,
                seconds=seconds,
            )
        time.sleep(poll_seconds)
    raise TimeoutError(
        f"no new Ready pod for selector {label_selector!r} after {timeout_seconds}s"
    )


def utcnow() -> datetime:
    return datetime.now(UTC)
