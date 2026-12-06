"""Python web framework adapters (FastAPI, Flask, Django)."""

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


def _python_version(root: Path) -> str:
    text = ""
    for name in ("pyproject.toml", "runtime.txt"):
        path = Path(root) / name
        if path.is_file():
            text += path.read_text(encoding="utf-8", errors="ignore")
    match = re.search(r"(?:requires-python|python-version)\s*=\s*[\"']?[^\d]*(\d+\.\d+)", text)
    if match:
        return match.group(1)
    match = re.search(r"python-(\d+\.\d+)", text)
    return match.group(1) if match else "3.12"


def django_wsgi_module(root: Path) -> str:
    """Resolve the WSGI module without importing Django settings."""
    manage = Path(root) / "manage.py"
    settings_module = "myproject.settings"
    if manage.is_file():
        text = manage.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"DJANGO_SETTINGS_MODULE[\"']?\s*,\s*[\"']([\w.]+)[\"']", text)
        if match:
            settings_module = match.group(1)
    project = settings_module.rsplit(".", 1)[0]
    if (Path(root) / project / "wsgi.py").is_file():
        return f"{project}.wsgi:application"
    for candidate in sorted(Path(root).glob("*/wsgi.py")):
        return f"{candidate.parent.name}.wsgi:application"
    return f"{project}.wsgi:application"


def django_warnings(root: Path) -> list[str]:
    """Warn about restrictive host/secret settings without mutating them."""
    warnings: list[str] = []
    for settings in sorted(Path(root).rglob("settings.py")):
        text = settings.read_text(encoding="utf-8", errors="ignore")
        hosts = re.search(r"ALLOWED_HOSTS\s*=\s*\[(.*?)\]", text, re.S)
        if hosts and '"*"' not in hosts.group(1) and "'*'" not in hosts.group(1):
            warnings.append(
                "Django ALLOWED_HOSTS is restrictive; the sandbox may reject the probe "
                "Host header. CloudForge does not modify settings.py."
            )
        if re.search(r"SECRET_KEY\s*=\s*[\"'][^\"']+[\"']", text):
            warnings.append(
                "Django SECRET_KEY is hardcoded in settings.py; rotate it and move it to "
                "a secret manager. CloudForge does not modify settings.py."
            )
    return warnings


def build_fastapi_adapter() -> Adapter:
    return Adapter(
        adapter_id="fastapi",
        adapter_version=adapter_version("fastapi"),
        frameworks=("fastapi",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.python.j2",
            default_port=8000,
            default_health_path="/healthz",
        ),
        route_discovery=RouteDiscoveryCapability(source="ast_full"),
        telemetry=TelemetryCapability(kind="native"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_flask_adapter() -> Adapter:
    return Adapter(
        adapter_id="flask",
        adapter_version=adapter_version("flask"),
        frameworks=("flask",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.python.j2",
            default_port=8000,
            default_health_path="/healthz",
        ),
        route_discovery=RouteDiscoveryCapability(source="ast_full"),
        telemetry=TelemetryCapability(kind="native"),
        warmup=WarmupCapability(seconds=5.0),
    )


def build_django_adapter() -> Adapter:
    return Adapter(
        adapter_id="django",
        adapter_version=adapter_version("django"),
        frameworks=("django",),
        build=BuildCapability(
            strategy="native_template",
            template_name="Dockerfile.django.j2",
            default_port=8000,
            default_health_path="/health",
        ),
        route_discovery=RouteDiscoveryCapability(
            source="tree_sitter_partial", partial=True
        ),
        telemetry=TelemetryCapability(kind="uninstrumented"),
        warmup=WarmupCapability(seconds=5.0),
    )


__all__ = [
    "build_django_adapter",
    "build_fastapi_adapter",
    "build_flask_adapter",
    "django_warnings",
    "django_wsgi_module",
]
