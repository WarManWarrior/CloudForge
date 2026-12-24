"""Adapter registry and build-plan construction."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.base import Adapter, BuildPlan
from cloudforge.adapters.byod import build_byod_adapter, build_paketo_adapter
from cloudforge.adapters.go_http import build_go_adapter, go_version
from cloudforge.adapters.node_web import (
    build_express_adapter,
    build_fastify_adapter,
    build_nestjs_adapter,
    build_nextjs_adapter,
)
from cloudforge.adapters.python_web import (
    build_django_adapter,
    build_fastapi_adapter,
    build_flask_adapter,
    django_warnings,
    django_wsgi_module,
)
from cloudforge.adapters.spring_boot import build_spring_adapter, spring_java_version
from cloudforge.adapters.versions import adapter_version
from cloudforge.contracts.models import CompiledArtifacts, CompilerConfig, Phase1Artifacts

_ADAPTERS: tuple[Adapter, ...] = (
    build_fastapi_adapter(),
    build_flask_adapter(),
    build_express_adapter(),
    build_nestjs_adapter(),
    build_fastify_adapter(),
    build_django_adapter(),
    build_spring_adapter(),
    build_go_adapter(),
    build_nextjs_adapter(),
    build_byod_adapter(),
    build_paketo_adapter(),
)


def list_adapters() -> list[Adapter]:
    return list(_ADAPTERS)


def get_adapter(framework: str) -> Adapter | None:
    for adapter in _ADAPTERS:
        if framework in adapter.frameworks or framework == adapter.adapter_id:
            return adapter
    return None


def resolve_adapter(framework: str) -> Adapter:
    return get_adapter(framework) or _ADAPTERS[0]


def _python_install(manager: str) -> str:
    if manager == "uv":
        return "pip install --no-cache-dir uv && uv sync --frozen --no-dev"
    if manager == "poetry":
        return (
            "pip install --no-cache-dir poetry && "
            "poetry config virtualenvs.create false && "
            "poetry install --only main --no-interaction"
        )
    if manager == "pyproject":
        return "pip install --no-cache-dir ."
    return "pip install --no-cache-dir -r requirements.txt"


def _node_install(manager: str) -> str:
    if manager == "pnpm":
        return "corepack enable && pnpm install --frozen-lockfile"
    if manager == "yarn":
        return "corepack enable && yarn install --frozen-lockfile"
    if manager == "npm":
        return "npm ci"
    return "npm install --omit=dev --no-audit --no-fund"


def _node_build(manager: str) -> str:
    if manager == "pnpm":
        return "pnpm run build"
    if manager == "yarn":
        return "yarn build"
    return "npm run build"


def _python_version(root: Path) -> str:
    import re

    text = ""
    for name in ("pyproject.toml", "runtime.txt"):
        path = root / name
        if path.is_file():
            text += path.read_text(encoding="utf-8-sig", errors="ignore")
    match = re.search(r"(?:requires-python|python-version)\s*=\s*[\"']?[^\d]*(\d+\.\d+)", text)
    if match:
        return match.group(1)
    match = re.search(r"python-(\d+\.\d+)", text)
    return match.group(1) if match else "3.12"


def build_plan(config: CompilerConfig, repo_path: Path | None = None) -> BuildPlan:
    """Return the adapter's build plan; no repository code is executed."""
    adapter = resolve_adapter(config.framework)
    framework = config.framework
    port = config.port or adapter.build.default_port
    health_path = config.health_path or adapter.build.default_health_path
    warnings: list[str] = []
    context: dict[str, object] = {
        "framework": framework,
        "port": port,
        "manager": config.manager,
        "native_addons": config.native_addons,
        "base_image": config.base_image,
        "build_command": config.build_command,
    }

    if framework == "spa":
        template = "Dockerfile.spa.j2"
        build_command = config.build_command
        if build_command is None and config.manager in {"npm", "pnpm", "yarn"}:
            build_command = _node_build(config.manager)
        context.update(
            {
                "cmd": [],
                "install_command": _node_install(config.manager),
                "build_command": build_command,
                "base_image": config.base_image
                or ("node:22-slim" if config.native_addons else "node:22-alpine"),
            }
        )
    elif framework in {"express", "nestjs", "fastify"}:
        template = adapter.build.template_name or "Dockerfile.express.j2"
        build_command = config.build_command
        if build_command is None and config.manager in {"npm", "pnpm", "yarn"}:
            build_command = _node_build(config.manager)
        context.update(
            {
                "cmd": ["node", config.runtime_entrypoint or config.entrypoint],
                "install_command": _node_install(config.manager),
                "build_command": build_command,
                "base_image": config.base_image
                or ("node:22-slim" if config.native_addons else "node:22-alpine"),
            }
        )
    elif framework == "django":
        template = "Dockerfile.django.j2"
        wsgi = django_wsgi_module(repo_path or Path("."))
        warnings.extend(django_warnings(repo_path or Path(".")))
        context.update(
            {
                "cmd": ["gunicorn", wsgi, "--bind", f"0.0.0.0:{port}", "--workers", "1"],
                "entrypoint": wsgi,
                "install_command": _python_install(config.manager),
                "python_version": _python_version(repo_path or Path(".")),
            }
        )
    elif framework == "flask":
        template = "Dockerfile.python.j2"
        context.update(
            {
                "cmd": [
                    "gunicorn",
                    "--bind",
                    f"0.0.0.0:{port}",
                    "--workers",
                    "1",
                    config.entrypoint,
                ],
                "install_command": _python_install(config.manager),
                "python_version": _python_version(repo_path or Path(".")),
            }
        )
    elif framework == "spring":
        template = "Dockerfile.spring.j2"
        build_tool = (
            "gradle"
            if (repo_path or Path(".")).joinpath("build.gradle").exists()
            or (repo_path or Path(".")).joinpath("build.gradle.kts").exists()
            else "maven"
        )
        context.update(
            {
                "cmd": ["java", "-jar", "app.jar"],
                "java_version": spring_java_version(repo_path or Path(".")),
                "server_port": port,
                "build_tool": build_tool,
            }
        )
    elif framework == "go":
        template = "Dockerfile.go.j2"
        context.update(
            {
                "cmd": ["/app"],
                "go_version": go_version(repo_path or Path(".")),
                "server_port": port,
            }
        )
    elif framework == "nextjs":
        template = "Dockerfile.nextjs.j2"
        context.update(
            {
                "cmd": ["npx", "next", "start", "-p", str(port)],
                "install_command": _node_install(config.manager),
                "build_command": "npm run build",
                "base_image": config.base_image or "node:22-slim",
                "buildpacks": adapter.build.buildpacks,
                "builder": "paketobuildpacks/builder-jammy-base",
            }
        )
    elif framework == "byod":
        dockerfile = (repo_path or Path(".")) / "Dockerfile"
        return BuildPlan(
            adapter_id=adapter.adapter_id,
            adapter_version=adapter.adapter_version,
            strategy="byod",
            template_name=None,
            context=context,
            dockerfile_text=dockerfile.read_text(encoding="utf-8-sig", errors="ignore")
            if dockerfile.is_file()
            else "",
            port=port,
            health_path=health_path,
            warmup_seconds=adapter.warmup.seconds,
            partial_discovery=True,
            prior_kind="uniform_prior",
        )
    else:
        template = "Dockerfile.python.j2"
        context.update(
            {
                "cmd": [
                    "uvicorn",
                    config.entrypoint,
                    "--host",
                    "0.0.0.0",
                    "--port",
                    str(port),
                    "--workers",
                    "1",
                    "--no-access-log",
                ],
                "install_command": _python_install(config.manager),
                "python_version": _python_version(repo_path or Path(".")),
            }
        )

    strategy = adapter.build.strategy
    return BuildPlan(
        adapter_id=adapter.adapter_id,
        adapter_version=adapter.adapter_version,
        strategy=strategy,
        template_name=template,
        context=context,
        buildpacks=adapter.build.buildpacks,
        port=port,
        health_path=health_path,
        warmup_seconds=adapter.warmup.seconds,
        partial_discovery=adapter.route_discovery.partial,
        prior_kind="uniform_prior" if adapter.route_discovery.partial else "ast",
        warnings=tuple(warnings),
    )


def adapter_metadata(config: CompilerConfig) -> dict[str, str]:
    adapter = resolve_adapter(config.framework)
    return {
        "adapter_id": adapter.adapter_id,
        "adapter_version": adapter.adapter_version,
        "build_strategy": adapter.build.strategy,
        "discovery_source": adapter.route_discovery.source,
        "telemetry_kind": adapter.telemetry.kind,
        "prior_kind": "uniform_prior" if adapter.route_discovery.partial else "ast",
    }


def freeze_artifact_metadata(
    phase1: Phase1Artifacts, compiled: CompiledArtifacts
) -> CompiledArtifacts:
    return compiled.model_copy(
        update={
            "adapter_id": phase1.adapter_id,
            "adapter_version": phase1.adapter_version,
            "build_strategy": phase1.build_strategy,
            "buildpacks_plan": phase1.buildpacks_plan,
            "prior_kind": phase1.prior_kind,
            "partial_discovery": phase1.partial_discovery,
        }
    )


__all__ = [
    "adapter_metadata",
    "adapter_version",
    "build_plan",
    "freeze_artifact_metadata",
    "get_adapter",
    "list_adapters",
    "resolve_adapter",
]
