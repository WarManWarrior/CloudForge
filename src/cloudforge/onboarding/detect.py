"""Static repository detection for tiered onboarding.

This module never imports Docker, executes subprocesses, or runs repository code.
It reads manifests/source text and, for Compose files, only calls
``yaml.safe_load`` to inspect service keys.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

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


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        value = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _load_compose(path: Path) -> dict[str, Any]:
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, yaml.YAMLError):
        return {}
    return value if isinstance(value, dict) else {}


def _python_text(root: Path) -> str:
    parts = [
        _read_text(root / name)
        for name in ("requirements.txt", "pyproject.toml", "uv.lock", "poetry.lock")
    ]
    return "\n".join(parts).lower()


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

    python = _python_text(root)
    if (root / "manage.py").exists() or "django" in python:
        return "django"
    if "fastapi" in python:
        return "fastapi"
    if "flask" in python:
        return "flask"

    pom = _read_text(root / "pom.xml").lower()
    if "spring-boot" in pom or "springframework" in pom:
        return "spring"
    if (root / "go.mod").exists():
        return "go"
    if (root / "Dockerfile").exists():
        return "byod"
    return "unknown"


def detect_manager(root: Path, framework: Framework) -> Manager:
    for filename, manager in _PYTHON_MANAGERS:
        if (root / filename).exists():
            return manager
    for filename, manager in _NODE_MANAGERS:
        if (root / filename).exists():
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
    if not detect_typescript_build(root):
        return None
    for candidate in ("src/server.ts", "src/app.ts", "src/index.ts", "server.ts", "app.ts"):
        path = root / candidate
        if path.exists():
            # Container entrypoints always use POSIX separators, including when
            # the analyzer runs on Windows.
            return f"dist/{path.stem}.js"
    return "dist/server.js"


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


def detect_backing_services(root: Path, framework: Framework) -> list[BackingService]:
    package = _node_package(root)
    dependencies = _dependency_names(package)
    python = _python_text(root)
    env_text = "\n".join(
        _read_text(root / name)
        for name in (".env.example", ".env.sample", ".env.template")
    ).lower()
    compose_text = " ".join(_service_names(root))
    evidence_pool = {
        "redis": {
            "redis",
            "valkey",
            "ioredis",
            "aioredis",
            "celery",
            "bullmq",
            "redis_url",
        },
        "postgres": {"psycopg", "asyncpg", "pg", "postgres", "postgresql", "database_url"},
        "mongodb": {"pymongo", "mongoose", "mongodb", "mongo_uri"},
    }
    drivers = {
        "redis": next(
            (
                name
                for name in ("ioredis", "redis", "aioredis", "celery", "bullmq")
                if name in dependencies or name in python
            ),
            None,
        ),
        "postgres": next(
            (
                name
                for name in ("psycopg", "asyncpg", "pg")
                if name in dependencies or name in python
            ),
            None,
        ),
        "mongodb": next(
            (name for name in ("pymongo", "mongoose") if name in dependencies or name in python),
            None,
        ),
    }
    services: list[BackingService] = []
    for name, tokens in evidence_pool.items():
        evidence: list[str] = []
        haystacks = {
            "python": python,
            "node": " ".join(sorted(dependencies)),
            "env": env_text,
            "compose": compose_text,
        }
        for source, text in haystacks.items():
            if any(token in text for token in tokens):
                evidence.append(source)
        if evidence:
            services.append(
                BackingService(
                    name=name,  # type: ignore[arg-type]
                    port=_BACKING_DEFAULTS[name],
                    evidence=evidence,
                    driver=drivers[name],
                )
            )
    return services


def _source_text(root: Path) -> str:
    parts: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in {
            ".py",
            ".js",
            ".ts",
            ".tsx",
            ".jsx",
            ".go",
            ".java",
            ".properties",
        }:
            continue
        if any(part in {"node_modules", ".git", ".venv", "__pycache__"} for part in path.parts):
            continue
        parts.append(_read_text(path))
    return "\n".join(parts)


def _first_match(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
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
    text = _source_text(root) + "\n" + _read_text(root / "Dockerfile")
    explicit_port = (
        _first_match(text, r"\bPORT\s*[=:]\s*[\"']?(\d{2,5})")
        or _first_match(text, r"--port\s+(\d{2,5})")
        or _first_match(text, r"app\.listen\(\s*(\d{2,5})")
        or _first_match(text, r"ListenAndServe\(\s*[\"']:(\d{2,5})")
        or _first_match(text, r"server\.port\s*=\s*(\d{2,5})")
        or _first_match(text, r"^\s*EXPOSE\s+(\d{2,5})")
    )
    if explicit_port:
        port = int(explicit_port)
        port_source = "source_detected"
    for candidate in _HEALTH_PRIORITY:
        if candidate in text:
            health = candidate
            health_source = "source_detected"
            break
    return port, health, port_source, health_source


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
