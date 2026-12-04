"""Shared windowed telemetry collector and Prometheus formatter (autoscaling ownership)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable

from cloudforge.contracts.models import TelemetryWindow
from cloudforge.telemetry.runtime_metrics import RuntimeMetrics

GaugeProvider = Callable[[], RuntimeMetrics | None]

_MAX_TRACKED_ROUTES = 256


class TelemetryCollector:
    """Thread-safe per-route request counter with tau-window snapshots."""

    def __init__(
        self,
        tau_seconds: float = 5.0,
        *,
        gauge_provider: GaugeProvider | None = None,
    ) -> None:
        self.tau_seconds = tau_seconds
        self.gauge_provider = gauge_provider
        self._lock = threading.Lock()
        self._total_counts: dict[tuple[str, str, str], int] = defaultdict(int)
        self._window_counts: dict[str, int] = defaultdict(int)
        self._window_unknown: int = 0
        self._window_start_ts: float = time.monotonic()
        self._shed_total: int = 0

    def record_shed(self) -> None:
        """Record one admission-control rejection."""
        with self._lock:
            self._shed_total += 1

    def record(self, framework: str, method: str, template_path: str) -> None:
        """Increment total and current-window counters for a canonical route."""
        with self._lock:
            if template_path == "__unmatched__" or (
                len(self._window_counts) >= _MAX_TRACKED_ROUTES
                and f"{framework}:{method}:{template_path}" not in self._window_counts
            ):
                self._window_unknown += 1
                self._total_counts[(framework, method, "__unmatched__")] += 1
                return

            route_id = f"{framework}:{method}:{template_path}"
            self._window_counts[route_id] += 1
            self._total_counts[(framework, method, template_path)] += 1

    def snapshot_window(self, elapsed_seconds: float | None = None) -> TelemetryWindow:
        """Return arrival rates (req/s) for the completed window and reset window counters."""
        with self._lock:
            now = time.monotonic()
            dt = elapsed_seconds if elapsed_seconds is not None else self.tau_seconds
            dt = max(dt, 1e-6)
            rates = {rid: cnt / dt for rid, cnt in self._window_counts.items()}
            unknown_rps = self._window_unknown / dt
            start_ts = self._window_start_ts
            self._window_counts.clear()
            self._window_unknown = 0
            self._window_start_ts = now
            return TelemetryWindow(
                window_start_ts=start_ts,
                tau_seconds=dt,
                route_rates_rps=rates,
                unknown_route_rps=unknown_rps,
            )

    def render_prometheus_metrics(self) -> str:
        """Render Prometheus text exposition format."""
        lines = [
            "# HELP cloudforge_route_requests_total Total HTTP requests per canonical route.",
            "# TYPE cloudforge_route_requests_total counter",
        ]
        with self._lock:
            for (fw, method, route), cnt in sorted(self._total_counts.items()):
                lines.append(
                    f'cloudforge_route_requests_total{{framework="{fw}",'
                    f'method="{method}",route="{route}"}} {cnt}'
                )
            lines.append(
                "# HELP cloudforge_requests_shed_total Admission-control 429 responses."
            )
            lines.append("# TYPE cloudforge_requests_shed_total counter")
            lines.append(f"cloudforge_requests_shed_total {self._shed_total}")
        if self.gauge_provider is not None:
            metrics = self.gauge_provider()
            if metrics is not None:
                lines.extend(
                    [
                        "# HELP cloudforge_pod_cpu_usage_usec Cumulative cgroup CPU usage.",
                        "# TYPE cloudforge_pod_cpu_usage_usec counter",
                        f"cloudforge_pod_cpu_usage_usec {metrics.cpu_usage_usec}",
                        "# HELP cloudforge_pod_memory_working_set_bytes Current cgroup memory.",
                        "# TYPE cloudforge_pod_memory_working_set_bytes gauge",
                        (
                            "cloudforge_pod_memory_working_set_bytes "
                            f"{metrics.memory_working_set_bytes}"
                        ),
                    ]
                )
                if metrics.cpu_quota_cores is not None:
                    lines.extend(
                        [
                            "# HELP cloudforge_pod_cpu_quota_cores Effective CPU quota.",
                            "# TYPE cloudforge_pod_cpu_quota_cores gauge",
                            f"cloudforge_pod_cpu_quota_cores {metrics.cpu_quota_cores}",
                        ]
                    )
                if metrics.memory_limit_bytes is not None:
                    lines.extend(
                        [
                            "# HELP cloudforge_pod_memory_limit_bytes Effective memory limit.",
                            "# TYPE cloudforge_pod_memory_limit_bytes gauge",
                            f"cloudforge_pod_memory_limit_bytes {metrics.memory_limit_bytes}",
                        ]
                    )
        return "\n".join(lines) + "\n"
