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
from cloudforge.app_startup import iter_source_files


def go_version(root: Path) -> str:
    go_mod = Path(root) / "go.mod"
    if go_mod.is_file():
        match = re.search(
            r"^go\s+(\d+\.\d+)", go_mod.read_text(encoding="utf-8", errors="ignore"), re.M
        )
        if match:
            return match.group(1)
    return "1.22"


def go_main_package(root: Path) -> str:
    """The folder holding ``package main``: the root, else the shallowest one."""

    root = Path(root)
    folders = {
        path.parent.relative_to(root)
        for path in iter_source_files(root, {".go"})
        if not path.name.endswith("_test.go")
        and re.search(
            r"^package\s+main\b.*^func\s+main\s*\(",
            path.read_text(encoding="utf-8", errors="ignore"),
            re.M | re.S,
        )
    }
    if not folders:
        return "."
    names = ("server", "api", "app", "web", "main")

    def rank(folder: Path) -> tuple[int, int, str]:
        known = names.index(folder.name) if folder.name in names else len(names)
        return len(folder.parts), known, folder.as_posix()

    best = min(folders, key=rank).as_posix()
    if best == "." or not re.fullmatch(r"[A-Za-z0-9_./-]+", best):
        return "."
    return f"./{best}"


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


__all__ = ["build_go_adapter", "go_main_package", "go_version"]
