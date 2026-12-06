"""Sibling k6 transport tests: no host-unresolvable runner /tmp bind mount."""

from __future__ import annotations

import shutil
from pathlib import Path

from cloudforge.contracts.models import OrthogonalStep
from cloudforge.sandbox.runner import prepare_sibling_k6_command

_STEP = OrthogonalStep(
    step_index=0,
    target_route_id="fastapi:GET:/health",
    target_vus=2,
    baseline_vus=1,
    duration_seconds=3.0,
)


def _command(tmp_path: Path, *, volume: str | None):
    return prepare_sibling_k6_command(
        network_name="cloudforge-sandbox-isolated",
        route_objs=[
            {
                "route_id": "fastapi:GET:/health",
                "method": "GET",
                "url": "http://app:8000/health",
                "payload": "{}",
            }
        ],
        target_idx=0,
        step=_STEP,
        k6_script_text="export default function () {}\n",
        k6_volume=volume,
        k6_root=tmp_path,
    )


def test_named_volume_command_never_mounts_runner_tmp(tmp_path: Path) -> None:
    run_dir, cmd, summary_path = _command(tmp_path, volume="cloudforge-k6")
    joined = " ".join(cmd)
    assert "cloudforge-k6:/scripts" in cmd
    assert f"/scripts/{run_dir.name}/orthogonal_probe.js" in cmd
    assert f"/scripts/{run_dir.name}/summary.json" in cmd
    assert "/tmp" not in joined
    assert summary_path == run_dir / "summary.json"
    assert (run_dir / "orthogonal_probe.js").is_file()
    shutil.rmtree(run_dir, ignore_errors=True)


def test_host_fallback_uses_a_host_resolvable_directory(tmp_path: Path) -> None:
    run_dir, cmd, summary_path = _command(tmp_path, volume=None)
    assert f"{run_dir}:/scripts" in cmd
    assert "/scripts/summary.json" in cmd
    assert summary_path == run_dir / "summary.json"
    shutil.rmtree(run_dir, ignore_errors=True)
