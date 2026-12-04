"""Live end-to-end Stage 3a Docker + cgroups v2 + k6 smoke test."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.sandbox.runner import run_sandbox_profiling
from cloudforge.sandbox.schedule import check_matrix_identifiability

REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [pytest.mark.integration, pytest.mark.docker]


def test_live_sandbox_runner_produces_full_rank_dataset() -> None:
    env = os.environ.copy()
    if env.get("USERPROFILE") and "DOCKER_CONFIG" not in env:
        env["DOCKER_CONFIG"] = str(Path(env["USERPROFILE"]) / ".docker-cloudforge")

    image_tag = "cloudforge-sprint4-smoke:test"
    subprocess.run(
        ["docker", "build", "-t", image_tag, str(REPO_ROOT / "corpus" / "fastapi_app")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    all_routes = {
        r.route_id: r for r in analyze_repository(REPO_ROOT / "corpus" / "fastapi_app")
    }
    subset = [
        all_routes["fastapi:GET:/health"],
        all_routes["fastapi:GET:/json-matrix-md"],
        all_routes["fastapi:GET:/crypto-pbkdf2-heavy"],
    ]

    dataset = run_sandbox_profiling(
        image_tag=image_tag,
        app_name="sprint4-smoke-fastapi",
        framework="fastapi",
        routes=subset,
        probe_path="/health",
        k6_script=REPO_ROOT / "corpus" / "k6" / "orthogonal_probe.js",
        container_port=8000,
        concurrency_levels=[2, 5],
        baseline_vus=1,
        window_duration_seconds=3.0,
        capacity_cfs_quota_cores=0.5,
        capacity_vus_levels=[1, 4],
    )

    assert dataset.egress_isolation_verified is True
    assert dataset.delta_t_boot_seconds > 0.0
    assert dataset.m_idle_bytes > 0
    assert dataset.m_peak_bytes >= dataset.m_idle_bytes
    assert len(dataset.windows) == 6
    assert all(w.http_error_count == 0 for w in dataset.windows)

    rank, cond, identifiable = check_matrix_identifiability(dataset.X_cpu_rates)
    assert rank == 3
    assert identifiable is True, f"Matrix not identifiable: rank={rank}, cond={cond}"
    assert len(dataset.capacity_probes) == 2
