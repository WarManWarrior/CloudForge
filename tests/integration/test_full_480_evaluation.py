"""Integration test running the full 480-run calibrated simulation and evidence bundle."""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

from cloudforge.evaluation.analysis import write_evidence_bundle
from cloudforge.evaluation.harness import run_480_campaign

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_full_480_run_evaluation_and_evidence_bundle() -> None:
    runs = run_480_campaign(REPO_ROOT / "benchmarks")
    assert len(runs) == 480
    assert all(r.execution_mode == "calibrated_simulation" for r in runs)

    out_dir = REPO_ROOT / "artifacts" / "sprint8"
    write_evidence_bundle(runs, out_dir)

    csv_path = out_dir / "evidence_480_runs.csv"
    summary_path = out_dir / "statistical_summary.json"
    report_path = out_dir / "evaluation_report.md"

    assert csv_path.exists()
    assert summary_path.exists()
    assert report_path.exists()

    with csv_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 480

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["total_runs"] == 480
    assert summary["execution_modes"] == ["calibrated_simulation"]
    assert len(summary["comparisons_arm_g_vs_baselines"]) > 0

    arm_g = [r for r in runs if r.arm == "Arm-G"]
    arm_a = [r for r in runs if r.arm == "Arm-A"]
    assert statistics.mean(r.sla_violation_rate for r in arm_g) < statistics.mean(
        r.sla_violation_rate for r in arm_a
    )
    assert statistics.mean(r.p95_latency_ms for r in arm_g) < statistics.mean(
        r.p95_latency_ms for r in arm_a
    )
