"""Pre-registered static resource-vector scoring and Stage 1 repository analysis."""

from __future__ import annotations

import re
from pathlib import Path

from cloudforge.adapters import get_adapter
from cloudforge.adapters.discovery import (
    discover_django_urls,
    discover_go_routes,
    discover_nextjs_routes,
    discover_spring_routes,
    health_probe_route,
)
from cloudforge.app_startup import iter_source_files
from cloudforge.ast_intel.js_analyzer import analyze_express_project
from cloudforge.ast_intel.python_analyzer import analyze_python_project
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FeatureTrace,
    HelperSubtreeRecord,
    RepositoryAnalysisResult,
    RouteRecord,
)

# Set by CloudForge, so never something the user has to fill in.
_MANAGED_ENV_KEYS = frozenset({"PORT"})

# Pre-registered static scoring weights (frozen prior to Sprint 1 k6 probing).
_CPU_BASE = 1.0
_CPU_LOOP_W = 1.5
_CPU_CRYPTO_W = 3.0
_CPU_SERIAL_W = 1.2
_CPU_DEPTH_W = 0.5
_CPU_SECONDS_SCALE = 0.0005

_MEM_BASE = 1.0
_MEM_ALLOC_W = 2.0
_MEM_READ_W = 1.5
_MEM_ORM_W = 2.0
_MEM_SERIAL_W = 0.5
_MEM_BYTE_SECONDS_SCALE = 1024.0


def compute_static_scores(
    trace: FeatureTrace, framework: str = "fastapi"
) -> tuple[float, float, float, float]:
    """Return (static_cpu_score, static_mem_score, w_cpu_static, w_mem_static)."""
    if framework == "express":
        cpu_score = (
            0.45
            + 0.75 * trace.loop_depth_weights
            + 3.0 * trace.crypto_calls
            + 0.6 * trace.sync_serialization_calls
            + 2.5 * trace.zero_fill_allocations
            + 0.25 * trace.call_graph_depth
        )
    else:
        cpu_score = (
            _CPU_BASE
            + _CPU_LOOP_W * trace.loop_depth_weights
            + _CPU_CRYPTO_W * trace.crypto_calls
            + _CPU_SERIAL_W * trace.sync_serialization_calls
            + _CPU_DEPTH_W * trace.call_graph_depth
        )
    mem_score = (
        _MEM_BASE
        + _MEM_ALLOC_W * trace.collection_allocations
        + _MEM_READ_W * trace.file_buffer_reads
        + _MEM_ORM_W * trace.orm_materializations
        + _MEM_SERIAL_W * trace.sync_serialization_calls
    )
    w_cpu_static = round(cpu_score * _CPU_SECONDS_SCALE, 8)
    w_mem_static = round(mem_score * _MEM_BYTE_SECONDS_SCALE, 4)
    return round(cpu_score, 6), round(mem_score, 6), w_cpu_static, w_mem_static


def _collect_source_files(root: Path, framework_hint: str | None) -> tuple[list[Path], list[Path]]:
    # Tests declare routes and read settings the running service never uses.
    files = sorted(iter_source_files(root, {".py", ".js", ".mjs", ".cjs", ".ts"}))
    py_files = [
        path
        for path in files
        if path.suffix == ".py" and framework_hint in (None, "fastapi", "flask")
    ]
    js_files = [
        path
        for path in files
        if path.suffix != ".py" and framework_hint in (None, "express")
    ]
    return py_files, js_files


def _declared_env_keys(root: Path) -> set[str]:
    """Names from the example env file; PORT is set by CloudForge itself."""

    keys: set[str] = set()
    for name in (".env.example", ".env.sample", ".env.template"):
        try:
            text = (Path(root) / name).read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            continue
        keys.update(
            re.findall(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", text, re.MULTILINE)
        )
    return keys


def _adapter_env_keys(root: Path, framework: str) -> list[str]:
    keys = _declared_env_keys(root)
    if framework == "django":
        py_files, _ = _collect_source_files(root, "fastapi")
        keys.update(analyze_python_project(py_files, root)[3] if py_files else [])
    elif framework in {"nestjs", "fastify", "nextjs"}:
        _, js_files = _collect_source_files(root, "express")
        keys.update(analyze_express_project(js_files, root)[3] if js_files else [])
    return sorted(keys - _MANAGED_ENV_KEYS)


_ADAPTER_FRAMEWORKS = {"django", "spring", "go", "nextjs", "nestjs", "fastify", "byod"}


def _uniform_routes(
    framework: str,
    items,
    *,
    adapter_id: str,
    adapter_version: str,
    discovery_source: str,
) -> list[RouteRecord]:
    routes: list[RouteRecord] = []
    for item in items:
        if len(item) == 2:
            method, path = "GET", item[0]
            handler = item[1]
        else:
            method, path, handler = item
        from cloudforge.adapters.uniform import uniform_route

        routes.append(
            uniform_route(
                framework=framework,
                path=path,
                handler_name=handler,
                source_file="static_discovery",
                adapter_id=adapter_id,
                adapter_version=adapter_version,
                discovery_source=discovery_source,
                method=method,
            )
        )
    return routes


def _adapter_analysis(
    root: Path, framework: str, health_path: str | None = None
) -> RepositoryAnalysisResult:
    adapter = get_adapter(framework)
    adapter_id = adapter.adapter_id if adapter is not None else framework
    version = adapter.adapter_version if adapter is not None else "0"
    source = adapter.route_discovery.source if adapter is not None else "uniform"
    partial = adapter.route_discovery.partial if adapter is not None else True
    routes: list[RouteRecord] = []

    if framework == "django":
        routes = _uniform_routes(
            "django",
            discover_django_urls(root),
            adapter_id=adapter_id,
            adapter_version=version,
            discovery_source=source,
        )
    elif framework == "spring":
        routes = _uniform_routes(
            "spring",
            discover_spring_routes(root),
            adapter_id=adapter_id,
            adapter_version=version,
            discovery_source=source,
        )
    elif framework == "go":
        routes = _uniform_routes(
            "go",
            discover_go_routes(root),
            adapter_id=adapter_id,
            adapter_version=version,
            discovery_source=source,
        )
    elif framework == "nextjs":
        routes = _uniform_routes(
            "nextjs",
            discover_nextjs_routes(root),
            adapter_id=adapter_id,
            adapter_version=version,
            discovery_source=source,
        )
    elif framework in {"nestjs", "fastify"}:
        _, js_files = _collect_source_files(root, "express")
        if js_files:
            js_routes, _, _, _ = analyze_express_project(js_files, root)
            from cloudforge.adapters.uniform import uniform_route

            routes = [
                uniform_route(
                    framework=framework,
                    path=route.path,
                    handler_name=route.handler_name,
                    source_file=route.source_file,
                    adapter_id=adapter_id,
                    adapter_version=version,
                    discovery_source=source,
                    method=route.method,
                )
                for route in js_routes
            ]
    if not routes:
        default_health = (
            health_path
            or (adapter.build.default_health_path if adapter is not None else "/health")
        )
        routes = [
            health_probe_route(
                framework=framework,
                health_path=default_health,
                adapter_id=adapter_id,
                adapter_version=version,
                discovery_source="health_probe",
            )
        ]

    return RepositoryAnalysisResult(
        frameworks=[framework],
        routes=routes,
        env_keys=_adapter_env_keys(root, framework),
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        adapter_versions={adapter_id: version},
        discovery_sources={adapter_id: source},
        partial_discovery=partial,
    )


def analyze_repository_full(
    root: Path,
    commit_sha: str | None = None,
    framework_hint: str | None = None,
    health_path: str | None = None,
) -> RepositoryAnalysisResult:
    """Run full Stage 1 static analysis including helpers and downstream call graphs."""
    if framework_hint in _ADAPTER_FRAMEWORKS:
        result = _adapter_analysis(root, framework_hint, health_path=health_path)
        return (
            result.model_copy(update={"commit_sha": commit_sha})
            if commit_sha is not None
            else result
        )

    py_files, js_files = _collect_source_files(root, framework_hint)

    all_routes: list[RouteRecord] = []
    all_helpers: dict[str, HelperSubtreeRecord] = {}
    all_call_graphs: dict[str, list[str]] = {}
    all_env_keys: set[str] = set()

    if py_files:
        py_routes, py_helpers, py_graphs, py_envs = analyze_python_project(py_files, root)
        all_routes.extend(py_routes)
        all_helpers.update(py_helpers)
        all_call_graphs.update(py_graphs)
        all_env_keys.update(py_envs)

    if js_files:
        js_routes, js_helpers, js_graphs, js_envs = analyze_express_project(js_files, root)
        all_routes.extend(js_routes)
        all_helpers.update(js_helpers)
        all_call_graphs.update(js_graphs)
        all_env_keys.update(js_envs)

    frameworks = sorted({r.framework for r in all_routes})
    all_env_keys |= {k for r in all_routes for k in r.env_keys} | _declared_env_keys(root)
    env_keys = sorted(all_env_keys - _MANAGED_ENV_KEYS)

    return RepositoryAnalysisResult(
        commit_sha=commit_sha,
        frameworks=frameworks,
        routes=all_routes,
        helpers=all_helpers,
        route_call_graphs=all_call_graphs,
        env_keys=env_keys,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )


def analyze_repository(
    root: Path, framework_hint: str | None = None, health_path: str | None = None
) -> list[RouteRecord]:
    """Extract and score all supported routes under `root`."""
    return analyze_repository_full(
        root, framework_hint=framework_hint, health_path=health_path
    ).routes
