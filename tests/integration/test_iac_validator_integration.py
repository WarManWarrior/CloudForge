"""Opt-in real IaC validation for rendered corpus bundles."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import (
    BackingServiceInput,
    CalibrationBounds,
    CompilerConfig,
)
from cloudforge.onboarding import classify_repository

pytestmark = [pytest.mark.integration, pytest.mark.iac]

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "repo_corpus"
FIXTURES = (
    "04_typescript_pnpm_native",
    "10_postgres_dependent",
    "07_spring_boot_no_dockerfile",
)


def _bounds(config: CompilerConfig) -> CalibrationBounds:
    mib = 1024 * 1024
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * mib,
        m_peak_bytes=128 * mib,
        c_max_mem_bytes=111 * mib,
        delta_t_boot_seconds=5.0,
        app_name=config.app_name,
        framework=config.framework,
    )


@pytest.mark.parametrize("fixture", FIXTURES)
def test_rendered_bundle_passes_real_static_validators(fixture: str) -> None:
    if os.getenv("CLOUDFORGE_IAC_REAL") != "1":
        pytest.skip("set CLOUDFORGE_IAC_REAL=1 to run real IaC validators")
    terraform = shutil.which(
        os.getenv("CLOUDFORGE_TERRAFORM_BIN", "terraform")
    ) or shutil.which("tofu")
    if not terraform:
        pytest.skip("terraform/tofu is required")
    if not shutil.which("helm"):
        pytest.skip("helm is required")

    path = CORPUS / fixture
    profile = classify_repository(path)
    framework = "spa" if profile.framework == "react" else profile.framework
    slug = fixture.replace("_", "-")
    config = CompilerConfig(
        app_name=f"iac-{slug}",
        framework=framework,  # type: ignore[arg-type]
        port=profile.port or 8000,
        health_path=profile.health_path,
        entrypoint=profile.runtime_entrypoint or "app:app",
        support_tier=profile.support_tier,
        manager=profile.manager if profile.manager != "none" else "requirements",
        adapter_id=profile.adapter_id,
        adapter_version=profile.adapter_version,
        build_strategy=profile.build_strategy,  # type: ignore[arg-type]
        backing_services=[
            BackingServiceInput.model_validate(service.model_dump())
            for service in profile.backing_services
        ],
        hostname=f"{slug}.example.com",
        environment="prod",
    )
    analysis = analyze_repository_full(
        path, framework_hint=framework, health_path=profile.health_path
    )
    phase1 = compile_phase1(analysis, config, repo_path=path)
    compiled = compile_phase2(
        analysis,
        _bounds(config),
        config,
        validate=False,
        phase1=phase1,
        repo_path=path,
        validate_iac=True,
    )
    assert compiled.iac_enabled is True
    assert compiled.terraform_files
    assert compiled.helm_files
    statuses = {
        name: item.get("status") for name, item in compiled.iac_validation.items()
    }
    assert statuses.get("terraform_validate") != "failed"
    assert statuses.get("helm_lint") != "failed"
    assert statuses.get("kubeconform") != "failed"
    assert "passed" in statuses.values() or all(
        status == "unavailable" for status in statuses.values()
    )
