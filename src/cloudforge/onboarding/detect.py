"""Static repository detection for tiered onboarding.

This module never imports Docker, executes subprocesses, or runs repository code.
It reads manifests/source text and, for Compose files, only calls
``yaml.safe_load`` to inspect service keys.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from cloudforge.app_startup import (
    direct_dependencies,
    find_node_entrypoint,
    find_python_start,
    iter_source_files,
    locked_dependencies,
    normalize_package,
    pyproject_dependencies,
    pyproject_is_installable,
    uses_poetry_only,
)
from cloudforge.onboarding.models import BackingService, Framework, Manager

_PYTHON_MANAGERS: tuple[tuple[str, Manager], ...] = (
    ("uv.lock", "uv"),
    ("poetry.lock", "poetry"),
    ("pyproject.toml", "pyproject"),
    ("requirements.txt", "requirements"),
)
_NODE_MANAGERS: tuple[tuple[str, Manager], ...] = (
    ("pnpm-lock.yaml", "pnpm"),
    ("yarn.lock", "yarn"),
    ("package-lock.json", "npm"),
    ("package.json", "npm"),
)
_NODE_FRAMEWORKS = frozenset({"express", "nestjs", "fastify", "nextjs", "react"})
_NATIVE_ADDONS = ("bcrypt", "sharp", "prisma", "@prisma/client", "canvas")
_HEALTH_PRIORITY = ("/healthz", "/health", "/readyz", "/ping", "/actuator/health")
_BACKING_DEFAULTS = {"redis": 6379, "postgres": 5432, "mongodb": 27017}
_CANDIDATE_DIRS = ("apps", "services", "packages", "examples")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        return ""


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _load_compose(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, yaml.YAMLError):
        return {}
    return value if isinstance(value, dict) else {}


def _python_packages(root: Path) -> set[str]:
    return direct_dependencies(root) | locked_dependencies(root)


def _node_package(root: Path) -> dict[str, Any]:
    return _load_json(root / "package.json")


def _dependency_names(package: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        dependencies = package.get(section)
        if isinstance(dependencies, dict):
            names.update(str(key).lower() for key in dependencies)
    return names


def detect_framework(root: Path) -> Framework:
    package = _node_package(root)
    dependencies = _dependency_names(package)
    if "next" in dependencies:
        return "nextjs"
    if dependencies & {"@nestjs/core", "@nestjs/common"}:
        return "nestjs"
    if "fastify" in dependencies:
        return "fastify"
    if "express" in dependencies:
        return "express"
    if dependencies & {"react", "react-dom", "vite"}:
        return "react"

    if (root / "manage.py").exists():
        return "django"
    # Lock files also list indirect packages, so they only count when the
    # repository doesn't name its own dependencies.
    packages = direct_dependencies(root) or locked_dependencies(root)
    named: list[Framework] = [
        framework
        for framework in ("django", "fastapi", "flask")
        if framework in packages
    ]
    if len(named) == 1:
        return named[0]
    for framework in named:
        # Several are installed: the one whose app object exists is the service.
        if find_python_start(root, framework) is not None:
            return framework
    if named:
        return named[0]

    pom = _read_text(root / "pom.xml").lower()
    if "spring-boot" in pom or "springframework" in pom:
        return "spring"
    if (root / "go.mod").exists():
        return "go"
    if (root / "Dockerfile").exists():
        return "byod"
    return "unknown"


def detect_manager(root: Path, framework: Framework) -> Manager:
    groups = (
        (_NODE_MANAGERS, _PYTHON_MANAGERS)
        if framework in _NODE_FRAMEWORKS
        else (_PYTHON_MANAGERS, _NODE_MANAGERS)
    )
    for group in groups:
        for filename, manager in group:
            if not (root / filename).exists():
                continue
            if filename == "pyproject.toml" and (root / "requirements.txt").exists():
                # A pyproject.toml that only configures tools, or lists no
                # dependencies, would install an app without its packages.
                if not (pyproject_is_installable(root) and pyproject_dependencies(root)):
                    continue
            if filename == "pyproject.toml" and uses_poetry_only(root):
                return "poetry"
            return manager
    if (root / "pom.xml").exists():
        return "maven"
    if (root / "build.gradle").exists() or (root / "build.gradle.kts").exists():
        return "gradle"
    if (root / "go.mod").exists():
        return "go_modules"
    return "none"


def detect_native_addons(root: Path) -> list[str]:
    dependencies = _dependency_names(_node_package(root))
    return [name for name in _NATIVE_ADDONS if name in dependencies]


def detect_typescript_build(root: Path) -> bool:
    package = _node_package(root)
    scripts = package.get("scripts")
    return (root / "tsconfig.json").exists() and isinstance(scripts, dict) and bool(
        scripts.get("build")
    )


def detect_runtime_entrypoint(root: Path) -> str | None:
    """The script Node should run, or None when it can't be worked out."""

    package = _node_package(root)
    return find_node_entrypoint(root, package) if package else None


def _service_names(root: Path) -> set[str]:
    names: set[str] = set()
    for filename in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        path = root / filename
        if not path.exists():
            continue
        compose = _load_compose(path)
        services = compose.get("services")
        if isinstance(services, dict):
            for service_name, service in services.items():
                names.add(str(service_name).lower())
                if isinstance(service, dict):
                    image = service.get("image")
                    if isinstance(image, str):
                        names.add(image.lower())
    return names


_BACKING_PACKAGES: dict[str, tuple[str, ...]] = {
    "redis": ("ioredis", "redis", "aioredis", "valkey", "celery", "bullmq", "django-redis"),
    "postgres": (
        "psycopg",
        "psycopg2",
        "psycopg2-binary",
        "asyncpg",
        "pg8000",
        "pg",
        "postgres",
    ),
    "mongodb": ("pymongo", "mongoose", "mongodb", "motor", "mongoengine", "beanie"),
}
_BACKING_ENV_RE = {
    "redis": re.compile(r"^\s*\w*(?:redis|valkey)\w*\s*=|=\s*[\"']?rediss?://", re.M),
    "postgres": re.compile(
        r"^\s*\w*(?:postgres|pghost)\w*\s*=|=\s*[\"']?postgres(?:ql)?(?:\+\w+)?://"
        r"|^\s*database_url\s*=\s*[\"']?\s*$",
        re.M,
    ),
    "mongodb": re.compile(r"^\s*\w*mongo\w*\s*=|=\s*[\"']?mongodb(?:\+srv)?://", re.M),
}
_BACKING_COMPOSE = {
    "redis": ("redis", "valkey"),
    "postgres": ("postgres", "pgvector", "postgis"),
    "mongodb": ("mongo",),
}


def detect_backing_services(root: Path, framework: Framework) -> list[BackingService]:
    dependencies = {
        normalize_package(name) if not name.startswith("@") else name
        for name in _dependency_names(_node_package(root))
    }
    python = _python_packages(root)
    env_text = _env_example_text(root).lower()
    compose_names = _service_names(root)
    services: list[BackingService] = []
    for name, packages in _BACKING_PACKAGES.items():
        evidence = [
            source
            for source, present in (
                ("python", any(package in python for package in packages)),
                ("node", any(package in dependencies for package in packages)),
                ("env", bool(_BACKING_ENV_RE[name].search(env_text))),
                (
                    "compose",
                    any(
                        token in service
                        for service in compose_names
                        for token in _BACKING_COMPOSE[name]
                    ),
                ),
            )
            if present
        ]
        if evidence:
            driver = next(
                (item for item in packages if item in dependencies or item in python), None
            )
            services.append(
                BackingService(
                    name=name,  # type: ignore[arg-type]
                    port=_BACKING_DEFAULTS[name],
                    evidence=evidence,
                    driver="psycopg" if driver in {"psycopg2", "psycopg2-binary"} else driver,
                )
            )
    return services


_COMMENT_RE = re.compile(r"^\s*(?:#|//|\*|/\*).*$", re.M)


def _source_text(root: Path) -> str:
    """The app's own code, without tests or whole-line comments."""

    suffixes = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".java", ".properties"}
    return "\n".join(
        _COMMENT_RE.sub("", _read_text(path)) for path in iter_source_files(root, suffixes)
    )


def _env_example_text(root: Path) -> str:
    return "\n".join(
        _read_text(root / name) for name in (".env.example", ".env.sample", ".env.template")
    )


def _first_match(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.MULTILINE)
    return match.group(1) if match else None


def detect_port_health(root: Path, framework: Framework) -> tuple[int, str, str, str]:
    defaults: dict[Framework, tuple[int, str]] = {
        "fastapi": (8000, "/healthz"),
        "flask": (8000, "/healthz"),
        "express": (3000, "/healthz"),
        "nestjs": (3000, "/health"),
        "fastify": (3000, "/health"),
        "django": (8000, "/health"),
        "spring": (8080, "/actuator/health"),
        "go": (8080, "/healthz"),
        "nextjs": (3000, "/api/health"),
        "react": (8080, "/"),
        "byod": (8000, "/health"),
        "unknown": (8000, "/healthz"),
    }
    port, health = defaults[framework]
    port_source = "framework_default"
    health_source = "framework_default"
    if framework == "nextjs":
        for candidate in (
            "pages/api/health.ts",
            "pages/api/health.js",
            "app/api/health/route.ts",
            "app/api/health/route.js",
        ):
            if (root / candidate).exists():
                health = "/api/health"
                health_source = "source_detected"
                break
    dockerfile = _read_text(root / "Dockerfile")
    text = _source_text(root)
    # Lower-case `port:` is as likely to be a database's, so only the app's own
    # PORT setting or a call that starts the server counts.
    explicit_port = next(
        (
            match
            for source, pattern in (
                (dockerfile, r"^\s*EXPOSE\s+(\d{2,5})"),
                (dockerfile, r"--port[\s=\",]+(\d{2,5})"),
                (text, r"process\.env\.PORT\s*(?:\|\||\?\?)\s*[\"']?(\d{2,5})"),
                (text, r"(?:getenv|environ\.get)\(\s*[\"']PORT[\"']\s*,\s*[\"']?(\d{2,5})"),
                (text, r"\bPORT\s*(?::\s*(?:int|number)\s*)?[=:]\s*[\"']?(\d{2,5})"),
                (text, r"--port[\s=]+(\d{2,5})"),
                (text, r"\.run\([^)]*\bport\s*=\s*(\d{2,5})"),
                (text, r"\.listen\(\s*(?:\{\s*port\s*:\s*)?(\d{2,5})"),
                (text, r"ListenAndServe\(\s*[\"'`][^\"'`:]*:(\d{2,5})"),
                (text, r"server\.port\s*=\s*(?:\$\{\w+:)?(\d{2,5})"),
            )
            if (match := _first_match(source, pattern))
        ),
        None,
    )
    example_port = _first_match(
        _env_example_text(root), r"^\s*(?:export\s+)?PORT\s*=\s*[\"']?(\d{2,5})"
    )
    for value, source_name in (
        (explicit_port, "source_detected"),
        (example_port, "env_example"),
    ):
        if value and 1 <= int(value) <= 65535:
            port, port_source = int(value), source_name
            break
    route = _health_route(root, framework)
    if route is not None:
        health, health_source = route, "source_detected"
    else:
        for candidate in _HEALTH_PRIORITY:
            pattern = rf"[\"'`](?:GET\s+)?/?{re.escape(candidate[1:])}/?[\"'`]"
            if re.search(pattern, text) or candidate in dockerfile:
                health = candidate
                health_source = "source_detected"
                break
    return port, health, port_source, health_source


def _health_route(root: Path, framework: Framework) -> str | None:
    """A GET route to probe, with router prefixes applied; `/` as a last resort."""

    if framework not in {"fastapi", "flask", "express"}:
        return None
    from cloudforge.ast_intel.scorer import analyze_repository_full

    try:
        routes = analyze_repository_full(root, framework_hint=framework).routes
    except Exception:  # noqa: BLE001 - unparseable source falls back to a text search
        return None
    paths = {route.path for route in routes if route.method.upper() == "GET"}
    for candidate in _HEALTH_PRIORITY:
        if candidate in paths:
            return candidate
    for candidate in _HEALTH_PRIORITY:
        nested = sorted(
            (
                path
                for path in paths
                if path.endswith(candidate) and not set("{:<") & set(path)
            ),
            key=len,
        )
        if nested:
            return nested[0]
    return "/" if "/" in paths else None


def detect_writable_paths(root: Path, framework: Framework) -> list[str]:
    paths = ["/tmp"]
    if framework == "nextjs":
        paths.append("/app/.next/cache")
    dockerfile = _read_text(root / "Dockerfile")
    for match in re.finditer(r"(/var/cache[^\s\"']*)", dockerfile):
        value = match.group(1).rstrip("/")
        if value and value not in paths:
            paths.append(value)
    return paths


def detect_byod_relaxed_required(root: Path) -> bool:
    """Detect root users or world-writable paths without mutating the Dockerfile."""
    dockerfile = _read_text(Path(root) / "Dockerfile")
    return bool(
        re.search(r"^\s*USER\s+(?:root|0)\s*$", dockerfile, re.MULTILINE)
        or re.search(r"chmod\s+777", dockerfile)
    )


def candidate_roots(root: Path) -> list[Path]:
    roots = [root]
    for parent_name in _CANDIDATE_DIRS:
        parent = root / parent_name
        if parent.is_dir():
            roots.extend(sorted(child for child in parent.iterdir() if child.is_dir())[:20])
    return roots


def detect_candidates(root: Path) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for candidate_root in candidate_roots(root):
        framework = detect_framework(candidate_root)
        relative = str(candidate_root.relative_to(root)) or "."
        key = (framework, relative)
        if framework != "unknown" and key not in seen:
            seen.add(key)
            candidates.append({"framework": framework, "path": relative})
    return candidates


__all__ = [
    "candidate_roots",
    "detect_backing_services",
    "detect_byod_relaxed_required",
    "detect_candidates",
    "detect_framework",
    "detect_manager",
    "detect_native_addons",
    "detect_port_health",
    "detect_runtime_entrypoint",
    "detect_typescript_build",
    "detect_writable_paths",
]
