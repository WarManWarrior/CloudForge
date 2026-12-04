"""Parse the CloudForge Prometheus text exposition format."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_LABEL_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)="((?:[^"\\]|\\.)*)"')

_GAUGES = {
    "cloudforge_pod_cpu_usage_usec": "cpu_usage_usec",
    "cloudforge_pod_memory_working_set_bytes": "memory_working_set_bytes",
    "cloudforge_pod_cpu_quota_cores": "cpu_quota_cores",
    "cloudforge_pod_memory_limit_bytes": "memory_limit_bytes",
    "cloudforge_requests_shed_total": "shed_total",
}


@dataclass(frozen=True)
class ParsedMetrics:
    route_counts: dict[str, float] = field(default_factory=dict)
    gauges: dict[str, float] = field(default_factory=dict)


def _metric_and_value(line: str) -> tuple[str, float] | None:
    if not line or line.startswith("#"):
        return None
    try:
        metric, value = line.rsplit(" ", 1)
        return metric, float(value)
    except ValueError:
        return None


def parse_metrics(text: str) -> ParsedMetrics:
    """Parse route counters and runtime gauges from one pod's /metrics text."""
    counts: dict[str, float] = {}
    gauges: dict[str, float] = {}
    for line in text.splitlines():
        parsed = _metric_and_value(line.strip())
        if parsed is None:
            continue
        metric, value = parsed
        if metric.startswith("cloudforge_route_requests_total"):
            labels = dict(_LABEL_RE.findall(metric))
            framework = labels.get("framework")
            method = labels.get("method")
            route = labels.get("route")
            if framework and method and route:
                counts[f"{framework}:{method}:{route}"] = value
            continue
        name = metric.split("{", 1)[0]
        key = _GAUGES.get(name)
        if key is not None:
            gauges[key] = value
    return ParsedMetrics(route_counts=counts, gauges=gauges)


def delta_counts(
    previous: dict[str, float] | None,
    current: dict[str, float],
) -> dict[str, float]:
    """Return per-route counter deltas, treating a missing/reset counter as 0."""
    if previous is None:
        return {route: 0.0 for route in current}
    return {
        route: max(0.0, current[route] - previous.get(route, 0.0))
        for route in current
    }
