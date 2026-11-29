"""Shared windowed telemetry collector and Prometheus formatter (autoscaling ownership)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from cloudforge.contracts.models import TelemetryWindow

_MAX_TRACKED_ROUTES = 256


class TelemetryCollector:
    """Thread-safe per-route request counter with tau-window snapshots."""

    def __init__(self, tau_seconds: float = 5.0) -> None:
        self.tau_seconds = tau_seconds
        self._lock = threading.Lock()
        self._total_counts: dict[tuple[str, str, str], int] = defaultdict(int)
        self._window_counts: dict[str, int] = defaultdict(int)
        self._window_unknown: int = 0
        self._window_start_ts: float = time.monotonic()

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
        return "\n".join(lines) + "\n"
