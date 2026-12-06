"""Go net/http adapter."""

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


def go_version(root: Path) -> str:
    go_mod = Path(root) / "go.mod"
    if go_mod.is_file():
        match = re.search(
            r"^go\s+(\d+\.\d+)", go_mod.read_text(encoding="utf-8", errors="ignore"), re.M
        )
        if match:
            return match.group(1)
    return "1.22"


def build_go_adapter() -> Adapter:
    return Adapter(
        adapter_id="go-http",
        adapter_version=adapter_version("go-http"),
        frameworks=("go",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.go.j2",
            default_port=8080,
            default_health_path="/healthz",
        ),
        route_discovery=RouteDiscoveryCapability(
            source="tree_sitter_partial", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=5.0),
    )


__all__ = ["build_go_adapter", "go_version"]
