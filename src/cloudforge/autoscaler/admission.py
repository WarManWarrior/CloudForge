"""Boot-window concurrency admission controller (Q-20, Q-33 Option 1)."""

from __future__ import annotations

import math
import threading

from cloudforge.contracts.models import AdmissionStatus

_EXEMPT_PATHS = frozenset({"/metrics", "/health", "/healthz", "/readyz", "/ping"})


def compute_concurrency_cap(
    active_replicas: int,
    c_max_cpu_cores: float,
    cpu_seconds_per_request: float,
    service_time_seconds: float = 0.05,
) -> int:
    """Convert CPU core capacity into an in-flight request concurrency cap (Q-33 Option 1)."""
    tau_svc = max(service_time_seconds, 1e-4)
    w_cpu_rate = max(cpu_seconds_per_request / tau_svc, 1e-6)
    return max(1, math.floor((max(1, active_replicas) * c_max_cpu_cores) / w_cpu_rate))


def _route_path_from_id(route_id: str) -> str:
    parts = route_id.split(":", 2)
    return parts[2] if len(parts) == 3 else route_id


class ConcurrencyAdmissionController:
    """Thread-safe boot-window concurrency gate with health/metrics exemptions."""

    def __init__(
        self,
        *,
        active_replicas: int = 1,
        c_max_cpu_cores: float = 1.0,
        cpu_seconds_per_request: float = 0.005,
        service_time_seconds: float = 0.05,
        boot_window_active: bool = False,
        always_enforce: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._active_in_flight = 0
        self._admitted_total = 0
        self._shed_total = 0
        self._boot_window_active = boot_window_active
        self._always_enforce = always_enforce
        self._cap = compute_concurrency_cap(
            active_replicas,
            c_max_cpu_cores,
            cpu_seconds_per_request,
            service_time_seconds,
        )

    def update_limits(
        self,
        *,
        active_replicas: int,
        c_max_cpu_cores: float,
        cpu_seconds_per_request: float = 0.005,
        service_time_seconds: float = 0.05,
        boot_window_active: bool | None = None,
    ) -> int:
        """Recompute concurrency cap and optionally toggle boot-window enforcement."""
        with self._lock:
            self._cap = compute_concurrency_cap(
                active_replicas,
                c_max_cpu_cores,
                cpu_seconds_per_request,
                service_time_seconds,
            )
            if boot_window_active is not None:
                self._boot_window_active = boot_window_active
            return self._cap

    def try_acquire(self, route_id: str) -> bool:
        """Attempt to admit an incoming request; exempts health & /metrics routes."""
        if _route_path_from_id(route_id) in _EXEMPT_PATHS:
            return True

        with self._lock:
            enforcing = self._boot_window_active or self._always_enforce
            if enforcing and self._active_in_flight >= self._cap:
                self._shed_total += 1
                return False
            self._active_in_flight += 1
            self._admitted_total += 1
            return True

    def release(self, route_id: str) -> None:
        """Release an in-flight slot; no-op for exempt routes."""
        if _route_path_from_id(route_id) in _EXEMPT_PATHS:
            return
        with self._lock:
            if self._active_in_flight > 0:
                self._active_in_flight -= 1

    def status(self) -> AdmissionStatus:
        """Return current admission controller counters."""
        with self._lock:
            return AdmissionStatus(
                active_in_flight=self._active_in_flight,
                concurrency_cap=self._cap,
                boot_window_active=self._boot_window_active,
                admitted_total=self._admitted_total,
                shed_total=self._shed_total,
            )
