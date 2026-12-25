"""Unit tests for Stage 2 sizing formulas, Q-31 probe selection, and Jinja2 compiler."""

from __future__ import annotations

import yaml

from cloudforge.compiler.compiler import compile_phase1, compile_phase2, select_probe_path
from cloudforge.compiler.sizing import compute_resource_spec
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CalibrationBounds,
    CompilerConfig,
    FeatureTrace,
    RepositoryAnalysisResult,
    RouteRecord,
)


def _dummy_route(path: str, framework: str = "fastapi", method: str = "GET") -> RouteRecord:
    return RouteRecord(
        route_id=f"{framework}:{method}:{path}",
        framework=framework,  # type: ignore[arg-type]
        method=method,
        path=path,
        handler_name="handler",
        source_file="app.py",
        ast_hash="a" * 64,
        env_keys=["DB_PASSWORD"],
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=0.0005,
        w_mem_static=1024.0,
        feature_trace=FeatureTrace(
            loop_depth_weights=0.0,
            crypto_calls=0,
            sync_serialization_calls=0,
            collection_allocations=0,
            file_buffer_reads=0,
            orm_materializations=0,
            call_graph_depth=0,
        ),
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )


def test_shetty_cpu_and_empirical_memory_sizing() -> None:
    mib = 1024 * 1024
    bounds = CalibrationBounds(
        c_max_cpu_cores=1.5,
        m_idle_bytes=40 * mib,
        m_peak_bytes=140 * mib,
        c_max_mem_bytes=115 * mib,
        theta_safety=0.75,
    )
    spec = compute_resource_spec(bounds)
    assert spec.cpu_request == "1125m"
    assert spec.cpu_limit is None
    assert spec.memory_request == "155Mi"
    assert spec.memory_limit == "182Mi"


def test_q31_probe_priority_and_warning_fallback() -> None:
    path, warn = select_probe_path([_dummy_route("/health"), _dummy_route("/healthz")])
    assert path == "/healthz"
    assert warn is None

    path2, warn2 = select_probe_path([_dummy_route("/ping"), _dummy_route("/health")])
    assert path2 == "/health"
    assert warn2 is None

    path3, warn3 = select_probe_path([_dummy_route("/items")])
    assert path3 == "/healthz"
    assert warn3 is not None
    assert "/healthz" in warn3


def test_phase1_and_phase2_manifests_enforce_security_and_no_cpu_limit() -> None:
    analysis = RepositoryAnalysisResult(
        frameworks=["fastapi"],
        routes=[_dummy_route("/health")],
        env_keys=["API_TOKEN", "APP_ENV"],
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )
    cfg = CompilerConfig(
        app_name="sample-api",
        framework="fastapi",
        image_repo="ghcr.io/cloudforge/sample-api",
        image_tag="v1",
        entrypoint="app:app",
        port=8000,
    )
    p1 = compile_phase1(analysis, cfg)
    assert "USER 10001" in p1.dockerfile
    assert p1.probe_path == "/health"

    mib = 1024 * 1024
    bounds = CalibrationBounds(
        c_max_cpu_cores=0.5,
        m_idle_bytes=32 * mib,
        m_peak_bytes=96 * mib,
        c_max_mem_bytes=74 * mib,
    )
    artifacts = compile_phase2(analysis, bounds, cfg, validate=False)
    dep = yaml.safe_load(artifacts.k8s_deployment)
    container = dep["spec"]["template"]["spec"]["containers"][0]

    assert "cpu" in container["resources"]["requests"]
    assert "cpu" not in container["resources"]["limits"]
    assert container["resources"]["requests"]["cpu"] == "375m"
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["volumeMounts"][0]["mountPath"] == "/tmp"
    assert dep["spec"]["template"]["spec"]["volumes"][0]["emptyDir"] == {}
    env_names = [e["name"] for e in container["env"]]
    assert env_names == ["PORT", "API_TOKEN", "APP_ENV"]
    assert "secretKeyRef" in container["env"][1]["valueFrom"]
