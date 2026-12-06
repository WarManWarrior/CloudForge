"""Node.js framework adapters (Express, NestJS, Fastify, Next.js)."""

from __future__ import annotations

from cloudforge.adapters.base import (
    Adapter,
    BuildCapability,
    RouteDiscoveryCapability,
    TelemetryCapability,
    WarmupCapability,
)
from cloudforge.adapters.versions import adapter_version


def build_express_adapter() -> Adapter:
    return Adapter(
        adapter_id="express",
        adapter_version=adapter_version("express"),
        frameworks=("express",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.express.j2",
            default_port=3000,
            default_health_path="/healthz",
        ),
        route_discovery=RouteDiscoveryCapability(source="ast_full"),
        telemetry=TelemetryCapability(kind="native"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_nestjs_adapter() -> Adapter:
    return Adapter(
        adapter_id="nestjs",
        adapter_version=adapter_version("nestjs"),
        frameworks=("nestjs",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.express.j2",
            default_port=3000,
            default_health_path="/health",
        ),
        route_discovery=RouteDiscoveryCapability(
            source="tree_sitter_partial", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_fastify_adapter() -> Adapter:
    return Adapter(
        adapter_id="fastify",
        adapter_version=adapter_version("fastify"),
        frameworks=("fastify",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.express.j2",
            default_port=3000,
            default_health_path="/health",
        ),
        route_discovery=RouteDiscoveryCapability(
            source="tree_sitter_partial", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_nextjs_adapter() -> Adapter:
    return Adapter(
        adapter_id="nextjs",
        adapter_version=adapter_version("nextjs"),
        frameworks=("nextjs",),
        build=BuildCapability(
            strategy="paketo",
            template_name="Dockerfile.nextjs.j2",
            buildpacks=("paketo-buildpacks/nodejs",),
            default_port=3000,
            default_health_path="/api/health",
            warmup_seconds=10.0,
        ),
        route_discovery=RouteDiscoveryCapability(
            source="framework_filesystem", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=10.0),
    )


__all__ = [
    "build_express_adapter",
    "build_fastify_adapter",
    "build_nestjs_adapter",
    "build_nextjs_adapter",
]
