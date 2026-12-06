"""Synthetic health-probe route for BYOD images without route metadata."""

from __future__ import annotations

from cloudforge.adapters.uniform import uniform_route
from cloudforge.contracts.models import RouteRecord


def health_probe_route(
    *,
    framework: str,
    health_path: str,
    adapter_id: str,
    adapter_version: str,
    discovery_source: str = "health_probe",
) -> RouteRecord:
    path = health_path if health_path.startswith("/") else f"/{health_path}"
    return uniform_route(
        framework=framework,
        path=path,
        handler_name="health_probe",
        source_file="Dockerfile",
        adapter_id=adapter_id,
        adapter_version=adapter_version,
        discovery_source=discovery_source,
    )


__all__ = ["health_probe_route"]
