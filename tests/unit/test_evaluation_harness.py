"""Pure-Python unit tests for Layer 5 480-run harness, S1-S4, and statistics."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.evaluation.analysis import holm_bonferroni, paired_bootstrap_ci
from cloudforge.evaluation.harness import EXPERIMENT_CONFIGS
from cloudforge.evaluation.scenarios import (
    generate_scenario_windows,
    verify_s3_selective_reprofiling,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_benchmark_apps_have_four_routes_and_s3_selects_one() -> None:
    fa_routes = analyze_repository(
        REPO_ROOT / "benchmarks" / "fastapi_app", framework_hint="fastapi"
    )
    ex_routes = analyze_repository(
        REPO_ROOT / "benchmarks" / "express_app", framework_hint="express"
    )
    assert len(fa_routes) == 4
    assert len(ex_routes) == 4
    assert verify_s3_selective_reprofiling(REPO_ROOT / "benchmarks", "fastapi") == 1
    assert verify_s3_selective_reprofiling(REPO_ROOT / "benchmarks", "express") == 1


def test_experiment_matrix_and_scenarios() -> None:
    assert len(EXPERIMENT_CONFIGS) == 12
    assert sum(1 for c in EXPERIMENT_CONFIGS if c.arm == "Arm-B") == 6
    # 12 configs x 2 apps x 4 scenarios x 5 seeds = 480 runs
    assert len(EXPERIMENT_CONFIGS) * 2 * 4 * 5 == 480

    s1 = generate_scenario_windows("fastapi", "S1", seed=101)
    assert len(s1) == 16
    assert sum(s1[-1].route_rates_rps.values()) > sum(s1[0].route_rates_rps.values())

    s2 = generate_scenario_windows("express", "S2", seed=101)
    assert (
        s2[8].route_rates_rps["express:GET:/pbkdf2"]
        > s2[0].route_rates_rps["express:GET:/pbkdf2"]
    )


def test_paired_bootstrap_and_holm_bonferroni() -> None:
    deltas = [-12.0, -10.5, -11.0, -9.5, -13.0, -10.0]
    mean_d, med_d, lo, hi, p_raw = paired_bootstrap_ci(deltas, n_bootstrap=500, seed=7)
    assert mean_d < -9.0
    assert med_d < -9.0
    assert lo <= mean_d <= hi < 0.0
    assert p_raw < 0.05

    adj = holm_bonferroni([0.001, 0.04, 0.20])
    assert adj[0] == 0.003
    assert adj[1] == 0.08
    assert adj[2] == 0.20
