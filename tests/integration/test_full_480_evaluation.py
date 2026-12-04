"""Gated full 480-run test; never runs before pilot approval."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from cloudforge.evaluation.analysis import write_evidence_bundle
from cloudforge.evaluation.harness import run_480_campaign

pytestmark = pytest.mark.integration

if os.getenv("CLOUDFORGE_GATE_C_FULL_APPROVED") != "1":
    pytest.skip(
        "full 480-run matrix is blocked until the 40-run pilot is approved",
        allow_module_level=True,
    )

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_full_480_run_evaluation_and_evidence_bundle() -> None:
    calibration_dir = REPO_ROOT / "artifacts" / "gate_c" / "calibration"
    runs = run_480_campaign(REPO_ROOT / "benchmarks", calibration_dir)
    assert len(runs) == 480
    assert all(run.execution_mode == "calibrated_simulation" for run in runs)
    out_dir = REPO_ROOT / "artifacts" / "gate_c" / "full"
    write_evidence_bundle(runs, out_dir, title="Gate C Full 480-Run Matrix")
    assert (out_dir / "pilot_runs.csv").exists()
    assert (out_dir / "per_cell_statistics.csv").exists()
