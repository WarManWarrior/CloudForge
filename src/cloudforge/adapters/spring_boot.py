"""Spring Boot adapter."""

from __future__ import annotations

import re
from pathlib import Path

from cloudforge.adapters.base import (
    Adapter,
    BuildCapability,
    RouteDiscoveryCapability,
    TelemetryCapability,
    WarmupCapability,
)
from cloudforge.adapters.versions import adapter_version


def spring_java_version(root: Path) -> str:
    for name in ("pom.xml", "build.gradle", "build.gradle.kts"):
        path = Path(root) / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        match = re.search(
            r"(?:<java\.version>|<maven\.compiler\.(?:source|release)>|sourceCompatibility\s*=\s*[\"']?)(\d+(?:\.\d+)?)",
            text,
        )
        if match:
            value = match.group(1)
            return value.split(".")[0]
    return "21"


def build_spring_adapter() -> Adapter:
    return Adapter(
        adapter_id="spring-boot",
        adapter_version=adapter_version("spring-boot"),
        frameworks=("spring",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.spring.j2",
            default_port=8080,
            default_health_path="/actuator/health",
            warmup_seconds=45.0,
        ),
        route_discovery=RouteDiscoveryCapability(
            source="framework_introspection", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=45.0),
    )


__all__ = ["build_spring_adapter", "spring_java_version"]
