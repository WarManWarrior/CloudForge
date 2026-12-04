"""End-to-end Stage 1 -> Stage 3a -> Stage 3b -> Stage 2 Phase 2 integration test."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.calibration.calibrator import calibrate_from_sandbox
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import CompilerConfig
from cloudforge.sandbox.runner import run_sandbox_profiling

REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [pytest.mark.integration, pytest.mark.docker]


def test_end_to_end_stage1_to_phase2_pipeline() -> None:
    env = os.environ.copy()
    if env.get("USERPROFILE") and "DOCKER_CONFIG" not in env:
        env["DOCKER_CONFIG"] = str(Path(env["USERPROFILE"]) / ".docker-cloudforge")

    # Stage 1: Static Code Intelligence
    src_dir = REPO_ROOT / "corpus" / "fastapi_app"
    analysis = analyze_repository_full(src_dir, framework_hint="fastapi")
    cfg = CompilerConfig(
        app_name="e2e-fastapi",
        framework="fastapi",
        entrypoint="app:app",
        port=8000,
    )

    # Stage 2 (Phase 1): Synthesize Dockerfile & build image
    phase1 = compile_phase1(analysis, cfg)
    image_tag = "cloudforge-sprint5-e2e:test"
    with tempfile.TemporaryDirectory() as td:
        ctx = Path(td) / "app"
        shutil.copytree(src_dir, ctx)
        (ctx / "Dockerfile").write_text(phase1.dockerfile, encoding="utf-8")
        subprocess.run(
            ["docker", "build", "-t", image_tag, str(ctx)],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

    # Stage 3a: Isolated Sandbox Profiling (3-route subset)
    by_id = {r.route_id: r for r in analysis.routes}
    subset = [
        by_id["fastapi:GET:/health"],
        by_id["fastapi:GET:/json-matrix-md"],
        by_id["fastapi:GET:/crypto-pbkdf2-heavy"],
    ]
    dataset = run_sandbox_profiling(
        image_tag=image_tag,
        app_name=cfg.app_name,
        framework="fastapi",
        routes=subset,
        probe_path=phase1.probe_path,
        k6_script=REPO_ROOT / "corpus" / "k6" / "orthogonal_probe.js",
        container_port=cfg.port,
        concurrency_levels=[2, 5],
        baseline_vus=1,
        window_duration_seconds=3.0,
        capacity_cfs_quota_cores=0.5,
        capacity_vus_levels=[1, 4],
    )

    # Stage 3b: Prior-Centered Residual Ridge Calibration
    cal_result = calibrate_from_sandbox(dataset, subset)
    assert cal_result.c_max_cpu_cores > 0.0
    assert cal_result.c_max_mem_bytes > 0
    assert (
        cal_result.w_cpu_cal["fastapi:GET:/crypto-pbkdf2-heavy"]
        > cal_result.w_cpu_cal["fastapi:GET:/health"]
    )

    # Stage 2 (Phase 2): Calibrated Kubernetes Manifests + Hadolint/Kubeconform
    compiled = compile_phase2(analysis, cal_result.bounds, cfg, validate=True)
    assert compiled.hadolint_passed is True
    assert compiled.kubeconform_passed is True
    assert "cpu:" in compiled.k8s_deployment
