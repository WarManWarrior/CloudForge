"""BYOD Dockerfile adapter."""

from __future__ import annotations

from cloudforge.adapters.base import (
    Adapter,
    BuildCapability,
    RouteDiscoveryCapability,
    TelemetryCapability,
    WarmupCapability,
)
from cloudforge.adapters.versions import adapter_version


def build_byod_adapter() -> Adapter:
    return Adapter(
        adapter_id="byod",
        adapter_version=adapter_version("byod"),
        frameworks=("byod",),
        build=BuildCapability(
            strategy="byod",
            default_port=8000,
            default_health_path="/health",
        ),
        route_discovery=RouteDiscoveryCapability(
            source="health_probe", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_paketo_adapter() -> Adapter:
    return Adapter(
        adapter_id="paketo",
        adapter_version=adapter_version("paketo"),
        frameworks=(),
        build=BuildCapability(
            strategy="paketo",
            buildpacks=("paketo-buildpacks/procfile",),
            default_port=8080,
            default_health_path="/",
            warmup_seconds=10.0,
        ),
        route_discovery=RouteDiscoveryCapability(source="uniform", partial=True),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=10.0),
    )


__all__ = ["build_byod_adapter", "build_paketo_adapter"]
