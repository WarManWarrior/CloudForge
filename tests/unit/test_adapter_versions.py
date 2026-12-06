"""Per-adapter semantic versioning and selective invalidation."""

from __future__ import annotations

from cloudforge.adapters import ADAPTER_VERSIONS
from cloudforge.adapters.uniform import uniform_route
from cloudforge.ast_intel.diff_engine import diff_analyses
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FeatureTrace,
    RepositoryAnalysisResult,
    RouteRecord,
)

_TRACE = FeatureTrace(
    loop_depth_weights=0.0,
    crypto_calls=0,
    sync_serialization_calls=0,
    collection_allocations=0,
    file_buffer_reads=0,
    orm_materializations=0,
    call_graph_depth=0,
)


def _legacy(route_id: str = "fastapi:GET:/health") -> RouteRecord:
    return RouteRecord(
        route_id=route_id,
        framework="fastapi",
        method="GET",
        path="/health",
        handler_name="health",
        source_file="app.py",
        ast_hash="a" * 64,
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=0.001,
        w_mem_static=1024.0,
        feature_trace=_TRACE,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )


def _analysis(
    routes: list[RouteRecord],
    *,
    analyzer_version: str = ANALYZER_VERSION,
    scorer_version: str = SCORER_VERSION,
) -> RepositoryAnalysisResult:
    return RepositoryAnalysisResult(
        routes=routes,
        analyzer_version=analyzer_version,
        scorer_version=scorer_version,
    )


def test_versions_are_semantic_and_per_adapter() -> None:
    assert ADAPTER_VERSIONS["django"].count(".") == 2
    assert ADAPTER_VERSIONS["fastapi"] == "1.0.0"
    assert ADAPTER_VERSIONS["nestjs"].startswith("0.")


def test_adapter_version_change_reprofiles_only_that_route() -> None:
    fastapi = uniform_route(
        framework="fastapi",
        path="/health",
        handler_name="health",
        source_file="app.py",
        adapter_id="fastapi",
        adapter_version="1.0.0",
        discovery_source="ast_full",
    )
    django = uniform_route(
        framework="django",
        path="/health",
        handler_name="health",
        source_file="urls.py",
        adapter_id="django",
        adapter_version="1.0.0",
        discovery_source="tree_sitter_partial",
    )
    target_django = django.model_copy(update={"adapter_version": "1.1.0"})
    diff = diff_analyses(
        _analysis([fastapi, django]), _analysis([fastapi, target_django])
    )
    assert diff.reprofile_route_ids == [django.route_id]
    assert any(entry.reason == "adapter_version_changed" for entry in diff.entries)


def test_global_version_change_does_not_reprofile_non_legacy_adapters() -> None:
    legacy = _legacy()
    django = uniform_route(
        framework="django",
        path="/health",
        handler_name="health",
        source_file="urls.py",
        adapter_id="django",
        adapter_version="1.0.0",
        discovery_source="tree_sitter_partial",
    )
    base = _analysis([legacy, django], scorer_version="2")
    target = _analysis([legacy, django], scorer_version="3")
    diff = diff_analyses(base, target)
    assert legacy.route_id in diff.reprofile_route_ids
    assert django.route_id not in diff.reprofile_route_ids
