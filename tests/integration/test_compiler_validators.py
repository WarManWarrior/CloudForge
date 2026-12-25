"""Integration tests running real hadolint and kubeconform binaries on compiled artifacts."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.compiler.validators import validate_k8s_kubeconform
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CalibrationBounds,
    CompilerConfig,
    FeatureTrace,
    RepositoryAnalysisResult,
    RouteRecord,
)
from cloudforge.onboarding import classify_repository
from cloudforge.sandbox.isolation import generate_sandbox_network_policy

_MIB = 1024 * 1024


@pytest.mark.parametrize(
    ("framework", "entrypoint", "port"),
    [
        ("fastapi", "app:app", 8000),
        ("flask", "app:app", 5000),
        ("express", "app.js", 3000),
    ],
)
def test_real_hadolint_and_kubeconform_pass_all_frameworks(
    framework: str, entrypoint: str, port: int
) -> None:
    route = RouteRecord(
        route_id=f"{framework}:GET:/health",
        framework=framework,  # type: ignore[arg-type]
        method="GET",
        path="/health",
        handler_name="health",
        source_file="app.py",
        ast_hash="b" * 64,
        env_keys=["APP_ENV"],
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
    analysis = RepositoryAnalysisResult(
        frameworks=[framework],
        routes=[route],
        env_keys=["APP_ENV"],
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )
    cfg = CompilerConfig(
        app_name=f"demo-{framework}",
        framework=framework,  # type: ignore[arg-type]
        entrypoint=entrypoint,
        port=port,
    )
    bounds = CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * _MIB,
        m_peak_bytes=128 * _MIB,
        c_max_mem_bytes=111 * _MIB,
    )

    compiled = compile_phase2(analysis, bounds, cfg, validate=True)
    assert compiled.hadolint_passed is True
    assert compiled.kubeconform_passed is True


@pytest.mark.parametrize(
    "name",
    [
        "03_python_uv",
        "04_typescript_pnpm_native",
        "05_vite_react_spa",
        "06_django_no_dockerfile",
        "07_spring_boot_no_dockerfile",
        "08_go_http_no_dockerfile",
        "09_nextjs_ssr",
    ],
)
def test_every_stack_passes_real_hadolint(name: str) -> None:
    """A lint failure stops the whole pipeline, so each template has to be clean."""

    if shutil.which("hadolint") is None:
        pytest.skip("hadolint is not installed")
    root = Path(__file__).resolve().parents[1] / "fixtures" / "repo_corpus" / name
    profile = classify_repository(root)
    framework = "spa" if profile.framework == "react" else profile.framework
    compiled = compile_phase1(
        analyze_repository_full(root, framework_hint=framework),
        CompilerConfig(
            app_name="demo",
            framework=framework,
            manager=profile.manager,
            native_addons=profile.native_addons,
            runtime_entrypoint=profile.runtime_entrypoint,
            entrypoint="app.js" if framework == "express" else "app:app",
        ),
        validate=True,
        repo_path=root,
    )
    assert compiled.hadolint_passed


def test_q12_network_policy_passes_kubeconform() -> None:
    netpol = generate_sandbox_network_policy(namespace="cloudforge-sandbox")
    ok, out = validate_k8s_kubeconform([netpol])
    assert ok is True, out
