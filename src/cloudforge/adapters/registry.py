"""Adapter registry and build-plan construction."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from cloudforge.adapters.base import Adapter, BuildPlan
from cloudforge.adapters.byod import build_byod_adapter, build_paketo_adapter
from cloudforge.adapters.go_http import build_go_adapter, go_main_package, go_version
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
from cloudforge.app_startup import direct_dependencies, locked_dependencies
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
        # uv lives outside the virtualenv: `uv sync` removes what the lock omits.
        return (
            "/usr/local/bin/python -m pip install --no-cache-dir uv && "
            "/usr/local/bin/uv sync --frozen --no-dev"
        )
    if manager == "poetry":
        return (
            "pip install --no-cache-dir poetry==2.1.3 && "
            "poetry config virtualenvs.create false && "
            "poetry install --only main --no-interaction"
        )
    if manager == "pyproject":
        return "pip install --no-cache-dir ."
    return "pip install --no-cache-dir -r requirements.txt"


# Used only when the repository doesn't choose its own version.
_SERVER_VERSIONS = {"gunicorn": "23.0.0", "uvicorn": "0.34.0"}


def _server_install(server: str, manager: str, root: Path | None) -> str | None:
    """Install the web server when the repository doesn't list it itself."""

    if root is not None and server in direct_dependencies(root) | locked_dependencies(root):
        return None
    pinned = f"{server}=={_SERVER_VERSIONS[server]}"
    if manager == "uv":
        # A virtualenv synced by uv has no pip of its own.
        return (
            "/usr/local/bin/python -m pip --python /opt/venv/bin/python "
            f"install --no-cache-dir {pinned}"
        )
    return f"pip install --no-cache-dir {pinned}"


def _node_install(manager: str, root: Path | None = None) -> str:
    if manager == "pnpm":
        return "corepack enable && pnpm install --frozen-lockfile"
    if manager == "yarn":
        return "corepack enable && yarn install --frozen-lockfile"
    if manager == "npm":
        locked = root is None or any(
            (root / name).is_file() for name in ("package-lock.json", "npm-shrinkwrap.json")
        )
        # `npm ci` refuses to run without a lockfile.
        return "npm ci" if locked else "npm install --no-audit --no-fund"
    return "npm install --omit=dev --no-audit --no-fund"


def _node_dependencies(root: Path | None) -> set[str]:
    package = _package_json(root)
    names: set[str] = set()
    for section in ("dependencies", "devDependencies"):
        if isinstance(package.get(section), dict):
            names.update(package[section])
    return names


def _package_json(root: Path | None) -> dict[str, Any]:
    try:
        value = json.loads((root / "package.json").read_text("utf-8-sig")) if root else {}
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _node_build(manager: str, root: Path | None = None) -> str | None:
    """The build command, or None when package.json has no build script."""

    if root is not None and (root / "package.json").is_file():
        scripts = _package_json(root).get("scripts")
        if not isinstance(scripts, dict) or not scripts.get("build"):
            return None
    if manager == "pnpm":
        return "pnpm run build"
    if manager == "yarn":
        return "yarn build"
    return "npm run build"


_PYTHON_IMAGES = ("3.12", "3.13", "3.11", "3.10", "3.14", "3.9")


def _version_tuple(text: str) -> tuple[int, int]:
    major, minor = text.split(".")[:2]
    return int(major), int(minor)


def _satisfies(version: str, constraint: str) -> bool:
    current = _version_tuple(version)
    for operator, value in re.findall(r"(>=|<=|==|~=|!=|>|<|\^|~)?\s*(\d+(?:\.\d+)+)", constraint):
        wanted = _version_tuple(value)
        # `<3.13.5` and `>3.12.1` still allow later or earlier patches of that minor.
        patched = len(value.split(".")) > 2
        allowed = {
            ">=": current >= wanted,
            ">": current > wanted or (patched and current == wanted),
            "<=": current <= wanted,
            "<": current < wanted or (patched and current == wanted),
            "!=": patched or current != wanted,
            "^": current >= wanted and current[0] == wanted[0],
            "~=": current >= wanted and current[0] == wanted[0]
            if not patched
            else current == wanted,
        }.get(operator, current == wanted)
        if not allowed:
            return False
    return True


def _python_version(root: Path) -> str:
    """An exact pin when there is one, else the newest-tested version allowed."""

    def read(name: str) -> str:
        path = root / name
        return path.read_text(encoding="utf-8-sig", errors="ignore") if path.is_file() else ""

    pinned = re.match(r"\s*(?:python-)?(\d+\.\d+)", read(".python-version")) or re.search(
        r"python-(\d+\.\d+)", read("runtime.txt")
    )
    if pinned:
        return pinned.group(1)
    text = read("pyproject.toml")
    match = re.search(r"^\s*requires-python\s*=\s*[\"']([^\"']+)", text, re.M) or re.search(
        r"^\s*python\s*=\s*[\"']([^\"']+)", text, re.M
    )
    if match:
        return next(
            (item for item in _PYTHON_IMAGES if _satisfies(item, match.group(1))), "3.12"
        )
    return "3.12"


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
        "python_path": None if config.python_path == "." else f"/app/{config.python_path}",
        "server_install": None,
    }

    if framework == "spa":
        template = "Dockerfile.spa.j2"
        build_command = config.build_command
        if build_command is None and config.manager in {"npm", "pnpm", "yarn"}:
            build_command = _node_build(config.manager, repo_path)
        # Create React App writes to build/; Vite and most others write to dist/.
        output_dir = "build" if "react-scripts" in _node_dependencies(repo_path) else "dist"
        context.update(
            {
                "cmd": [],
                "output_dir": output_dir,
                "install_command": _node_install(config.manager, repo_path),
                "build_command": build_command or "npm run build",
                "base_image": config.base_image
                or ("node:22-slim" if config.native_addons else "node:22-alpine"),
            }
        )
    elif framework in {"express", "nestjs", "fastify"}:
        template = adapter.build.template_name or "Dockerfile.express.j2"
        build_command = config.build_command
        if build_command is None and config.manager in {"npm", "pnpm", "yarn"}:
            build_command = _node_build(config.manager, repo_path)
        context.update(
            {
                "cmd": ["node", config.runtime_entrypoint or config.entrypoint],
                "install_command": _node_install(config.manager, repo_path),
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
                "server_install": _server_install("gunicorn", config.manager, repo_path),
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
                    f"{config.entrypoint}()" if config.entrypoint_factory else config.entrypoint,
                ],
                "server_install": _server_install("gunicorn", config.manager, repo_path),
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
                "cmd": ["/app/server"],
                "go_package": go_main_package(repo_path or Path(".")),
                "go_version": go_version(repo_path or Path(".")),
                "server_port": port,
            }
        )
    elif framework == "nextjs":
        template = "Dockerfile.nextjs.j2"
        context.update(
            {
                "cmd": ["npx", "next", "start", "-p", str(port)],
                "install_command": _node_install(config.manager, repo_path),
                "build_command": _node_build(config.manager, repo_path) or "npx next build",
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
                    *(["--factory"] if config.entrypoint_factory else []),
                    "--host",
                    "0.0.0.0",
                    "--port",
                    str(port),
                    "--workers",
                    "1",
                    "--no-access-log",
                ],
                "server_install": _server_install("uvicorn", config.manager, repo_path),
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
