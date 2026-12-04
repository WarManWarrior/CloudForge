"""Run the 40-run Gate C pilot and validate per-cell/Pareto evidence."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from cloudforge.evaluation.analysis import write_evidence_bundle
from cloudforge.evaluation.harness import run_pilot_campaign

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
CALIBRATION = REPO_ROOT / "artifacts" / "gate_c" / "calibration"


def test_pilot_analysis_bundle(tmp_path: Path) -> None:
    if not CALIBRATION.exists():
        pytest.skip("Gate C calibration artifacts have not been generated")
    runs = run_pilot_campaign(CALIBRATION)
    assert len(runs) == 40
    write_evidence_bundle(runs, tmp_path, title="Gate C 40-Run Pilot")

    with (tmp_path / "pilot_runs.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 40
    assert {row["execution_mode"] for row in rows} == {"calibrated_simulation"}
    assert {row["metric_source"] for row in rows} == {"simulated_samples"}

    with (tmp_path / "per_cell_statistics.csv").open(encoding="utf-8") as handle:
        per_cell = list(csv.DictReader(handle))
    assert per_cell
    assert all(float(row["raw_p_value"]) > 0.0 for row in per_cell)
    assert {row["app_name"] for row in per_cell} == {"fastapi", "express"}
    assert {row["scenario"] for row in per_cell} == {"S2", "S3"}

    with (tmp_path / "pareto_frontier.csv").open(encoding="utf-8") as handle:
        pareto = list(csv.DictReader(handle))
    assert pareto
    summary = json.loads(
        (tmp_path / "statistical_summary.json").read_text(encoding="utf-8")
    )
    assert summary["total_runs"] == 40
    assert "per_cell" in summary
    assert "comparisons_arm_g_vs_baselines" not in summary
    assert (tmp_path / "evaluation_report.md").exists()
