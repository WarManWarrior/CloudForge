"""Opt-in Docker real-mode pipeline smoke (host-run k6 fallback path)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from cloudforge.control_plane.runner import RunnerRequest, execute_pipeline
from cloudforge.control_plane.settings import Settings

pytestmark = [pytest.mark.docker, pytest.mark.integration]

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_APP = REPO_ROOT / "corpus" / "fastapi_app"


def _require_real_mode() -> None:
    if os.getenv("CLOUDFORGE_RUNNER_REAL") != "1":
        pytest.skip("set CLOUDFORGE_RUNNER_REAL=1 to run the real-mode test")
    if shutil.which("docker") is None or shutil.which("buildctl") is None:
        pytest.skip("docker and buildctl are required")
    if not Path("/sys/fs/cgroup/cgroup.controllers").exists():
        pytest.skip("cgroups v2 are required for real sandbox profiling")


def test_real_pipeline_completes_without_phase1_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    _require_real_mode()
    # Progress callbacks target the API service; the unit test does not run it.
    monkeypatch.setattr(
        "cloudforge.control_plane.runner._report_stage", lambda *args, **kwargs: None
    )

    workspace = tmp_path / "workspace"
    repo_path = workspace / "project-1"
    repo_path.parent.mkdir(parents=True)
    shutil.copytree(CORPUS_APP, repo_path)

    settings = Settings(
        env="test",
        jwt_secret=None,
        runner_token=None,
        workspace_root=workspace,
        evidence_root=REPO_ROOT / "artifacts",
        benchmark_root=REPO_ROOT / "benchmarks",
        runner_mode="real",
        sandbox_builder="rootless_buildkit",
        build_mode="host",
        build_network="bridge",
        build_timeout_seconds=600,
        # Host-run tests use the host-resolvable temporary directory fallback.
        k6_volume=None,
        k6_root=tmp_path / "k6",
    )
    request = RunnerRequest(
        run_id="real-mode-0001",
        project_id="project-1",
        owner_id="owner-1",
        repo_path=str(repo_path),
        repo_url="https://github.com/example/corpus",
        framework="fastapi",
        mode="real",
        support_tier="tier1_native",
        port=8000,
        health_path="/health",
    )

    result = execute_pipeline(settings, request)

    assert result.status == "completed"
    assert result.execution_mode == "stage3a_docker_cgroups"
    assert result.phase1_fallback is False
    assert result.route_intelligence
    assert result.calibration_summary["available"] is True
