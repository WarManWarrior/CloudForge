"""Gate C per-cell statistics and Pareto tests."""

from __future__ import annotations

from cloudforge.contracts.models import BenchmarkRunResult
from cloudforge.evaluation.analysis import (
    holm_bonferroni,
    paired_bootstrap_ci,
    pareto_frontier,
    per_cell_comparisons,
    write_evidence_bundle,
)

APPS = ("fastapi", "express")
SCENARIOS = ("S1", "S2", "S3", "S4")
SEEDS = (101, 202, 303, 404, 505)


def _run(
    arm: str,
    label: str,
    app: str,
    scenario: str,
    seed: int,
    *,
    p99: float,
    cost: float = 100.0,
) -> BenchmarkRunResult:
    return BenchmarkRunResult(
        run_id=f"{label}:{app}:{scenario}:{seed}",
        execution_mode="calibrated_simulation",
        arm=arm,
        config_label=label,
        app_name=app,  # type: ignore[arg-type]
        scenario=scenario,  # type: ignore[arg-type]
        seed=seed,
        p50_latency_ms=10.0,
        p95_latency_ms=15.0,
        p99_latency_ms=p99,
        latency_sample_count=100,
        request_count=1000,
        sla_violation_rate=0.1,
        shed_429_rate=0.01,
        error_5xx_rate=0.0,
        oom_kills=0,
        memory_peak_bytes=100_000_000,
        cpu_throttle_ratio=0.0,
        allocated_mem_byte_seconds=cost,
        actual_mem_byte_seconds=50.0,
        mem_utilization_efficiency=0.5,
        replica_seconds=10.0,
        mape=0.0,
        ewma_convergence_error=0.0,
        metric_source="simulated_samples",
    )


def _runs() -> list[BenchmarkRunResult]:
    runs: list[BenchmarkRunResult] = []
    for app in APPS:
        for scenario in SCENARIOS:
            for seed in SEEDS:
                runs.append(
                    _run("Arm-G", "Arm-G-cloudforge-full", app, scenario, seed, p99=20.0)
                )
                runs.append(
                    _run("Arm-A", "Arm-A-hpa-default", app, scenario, seed, p99=30.0, cost=200.0)
                )
    return runs


def test_bootstrap_p_value_is_never_zero() -> None:
    mean, median, low, high, p_value = paired_bootstrap_ci(
        [-10.0] * 5, n_bootstrap=1000, seed=7
    )
    assert mean == -10.0
    assert median == -10.0
    assert low <= mean <= high
    assert p_value > 0.0
    assert p_value == 2.0 / 1001


def test_per_cell_comparisons_are_not_pooled() -> None:
    comparisons = per_cell_comparisons(_runs())
    assert len(comparisons) == 5 * 2 * 4
    assert all(comparison.n_pairs == 5 for comparison in comparisons)
    assert all(comparison.raw_p_value > 0.0 for comparison in comparisons)
    assert {comparison.app_name for comparison in comparisons} == set(APPS)
    assert {comparison.scenario for comparison in comparisons} == set(SCENARIOS)


def test_pareto_frontier_marks_dominated_points() -> None:
    points = pareto_frontier(_runs())
    assert len(points) == 2 * 4 * 2
    arm_g = [point for point in points if point.config_label == "Arm-G-cloudforge-full"]
    arm_a = [point for point in points if point.config_label == "Arm-A-hpa-default"]
    assert arm_g and arm_a
    assert all(not point.dominated for point in arm_g)
    assert all(point.dominated for point in arm_a)


def test_evidence_bundle_has_per_cell_and_pareto(tmp_path) -> None:
    write_evidence_bundle(_runs(), tmp_path, title="test pilot")
    assert (tmp_path / "pilot_runs.csv").exists()
    assert (tmp_path / "per_cell_statistics.csv").exists()
    assert (tmp_path / "pareto_frontier.csv").exists()
    assert (tmp_path / "statistical_summary.json").exists()
    assert (tmp_path / "evaluation_report.md").exists()
    assert holm_bonferroni([0.001, 0.04, 0.20]) == [0.003, 0.08, 0.20]
