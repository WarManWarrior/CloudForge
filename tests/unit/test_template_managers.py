"""Rendered native-template manager, native-addon, SPA, and security tests."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig
from cloudforge.onboarding import classify_repository

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "repo_corpus"


def _phase1(fixture_id: str, framework: str):
    path = CORPUS / fixture_id
    profile = classify_repository(path)
    config = CompilerConfig(
        app_name=f"template-{fixture_id.replace('_', '-')[:40]}",
        framework=framework,  # type: ignore[arg-type]
        entrypoint="app.js" if framework == "express" else "app:app",
        port=profile.port or 8000,
        support_tier=profile.support_tier,
        manager=profile.manager,
        native_addons=profile.native_addons,
        writable_paths=profile.writable_paths,
        runtime_entrypoint=profile.runtime_entrypoint,
    )
    hint = framework if framework in {"fastapi", "express"} else None
    analysis = analyze_repository_full(path, framework_hint=hint)
    return config, compile_phase1(analysis, config, validate=False)


def test_python_requirements_template() -> None:
    _, phase1 = _phase1("01_fastapi_requirements", "fastapi")
    assert "pip install --no-cache-dir -r requirements.txt" in phase1.dockerfile
    assert "USER 10001" in phase1.dockerfile


def test_python_uv_template_sets_project_environment() -> None:
    _, phase1 = _phase1("03_python_uv", "fastapi")
    assert "UV_PROJECT_ENVIRONMENT=/opt/venv" in phase1.dockerfile
    assert "uv sync --frozen --no-dev" in phase1.dockerfile


def test_npm_template_uses_ci() -> None:
    _, phase1 = _phase1("02_express_package_lock", "express")
    assert "npm ci" in phase1.dockerfile
    assert "node:22-alpine" in phase1.dockerfile


def test_pnpm_typescript_native_template_uses_slim_and_build() -> None:
    _, phase1 = _phase1("04_typescript_pnpm_native", "express")
    assert "pnpm install --frozen-lockfile" in phase1.dockerfile
    assert "pnpm run build" in phase1.dockerfile
    assert "node:22-slim" in phase1.dockerfile
    assert "dist/server.js" in phase1.dockerfile


def test_spa_template_renders_nginx() -> None:
    _, phase1 = _phase1("05_vite_react_spa", "spa")
    assert "npm run build" in phase1.dockerfile
    assert "nginxinc/nginx-unprivileged:1.27-alpine" in phase1.dockerfile
    assert phase1.probe_path == "/"


def test_relaxed_context_and_tier2_nmax() -> None:
    config = CompilerConfig(
        app_name="relaxed-app",
        framework="fastapi",
        support_tier="tier2_universal",
        stateless_confirmed=False,
        relaxed_security_context=True,
        writable_paths=["/tmp", "/var/cache"],
    )
    bounds = CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * 1024 * 1024,
        m_peak_bytes=128 * 1024 * 1024,
        c_max_mem_bytes=111 * 1024 * 1024,
        app_name=config.app_name,
        framework=config.framework,
    )
    compiled = compile_phase2(
        analyze_repository_full(CORPUS / "01_fastapi_requirements", framework_hint="fastapi"),
        bounds,
        config,
        validate=False,
    )
    assert "runAsNonRoot: false" in compiled.k8s_deployment
    assert "readOnlyRootFilesystem: false" in compiled.k8s_deployment
    assert 'cloudforge.io/n-max: "1"' in compiled.k8s_deployment
    assert "/var/cache" in compiled.k8s_deployment
    assert "runAsUser: 0" not in compiled.k8s_deployment
    assert "CF_N_MAX=1" in compiled.controller_config
