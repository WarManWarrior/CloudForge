"""Capability contracts for the framework adapter registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BuildStrategy = Literal["native_template", "byod", "paketo"]
DiscoverySource = Literal[
    "ast_full",
    "framework_introspection",
    "framework_filesystem",
    "tree_sitter_partial",
    "openapi",
    "health_probe",
    "user_k6",
    "uniform",
]
TelemetryKind = Literal["native", "uninstrumented"]
PriorKind = Literal["ast", "uniform_prior"]


@dataclass(frozen=True)
class BuildCapability:
    strategy: BuildStrategy
    template_name: str | None = None
    buildpacks: tuple[str, ...] = ()
    default_port: int = 8000
    default_health_path: str = "/healthz"
    warmup_seconds: float = 5.0


@dataclass(frozen=True)
class RouteDiscoveryCapability:
    source: DiscoverySource
    partial: bool = False


@dataclass(frozen=True)
class TelemetryCapability:
    kind: TelemetryKind = "uninstrumented"


@dataclass(frozen=True)
class WarmupCapability:
    seconds: float = 5.0


@dataclass(frozen=True)
class Adapter:
    adapter_id: str
    adapter_version: str
    frameworks: tuple[str, ...]
    build: BuildCapability
    route_discovery: RouteDiscoveryCapability
    telemetry: TelemetryCapability
    warmup: WarmupCapability


@dataclass(frozen=True)
class BuildPlan:
    adapter_id: str
    adapter_version: str
    strategy: BuildStrategy
    template_name: str | None
    context: dict[str, object]
    dockerfile_text: str | None = None
    buildpacks: tuple[str, ...] = ()
    port: int = 8000
    health_path: str = "/healthz"
    warmup_seconds: float = 5.0
    partial_discovery: bool = False
    prior_kind: PriorKind = "ast"
    warnings: tuple[str, ...] = ()


__all__ = [
    "Adapter",
    "BuildCapability",
    "BuildPlan",
    "BuildStrategy",
    "DiscoverySource",
    "PriorKind",
    "RouteDiscoveryCapability",
    "TelemetryCapability",
    "TelemetryKind",
    "WarmupCapability",
]
