"""Gate C per-cell statistics, Pareto frontier, and evidence bundle."""

from __future__ import annotations

import csv
import json
import random
import statistics
from pathlib import Path

from cloudforge.contracts.models import (
    BenchmarkRunResult,
    ParetoPoint,
    PerCellComparison,
)

METRICS = (
    "p99_latency_ms",
    "sla_violation_rate",
    "shed_429_rate",
    "error_5xx_rate",
    "allocated_mem_byte_seconds",
)
ARM_G = "Arm-G-cloudforge-full"


def paired_bootstrap_ci(
    deltas: list[float],
    n_bootstrap: int = 10_000,
    seed: int = 42,
) -> tuple[float, float, float, float, float]:
    """Return (mean, median, ci_low, ci_high, two_sided_p); p is never zero."""
    if not deltas:
        raise ValueError("Cannot bootstrap empty delta list")
    rng = random.Random(seed)
    n = len(deltas)
    mean_d = statistics.mean(deltas)
    median_d = statistics.median(deltas)
    boot_means = [
        statistics.mean([deltas[rng.randrange(n)] for _ in range(n)])
        for _ in range(n_bootstrap)
    ]
    boot_means.sort()
    low_idx = max(0, int(0.025 * n_bootstrap))
    high_idx = min(n_bootstrap - 1, int(0.975 * n_bootstrap))
    ge_zero = sum(1 for value in boot_means if value >= 0.0)
    le_zero = sum(1 for value in boot_means if value <= 0.0)
    p_val = min(
        1.0,
        2.0 * (1 + min(ge_zero, le_zero)) / (n_bootstrap + 1),
    )
    return mean_d, median_d, boot_means[low_idx], boot_means[high_idx], p_val


def holm_bonferroni(p_values: list[float]) -> list[float]:
    """Apply Holm-Bonferroni step-down multiple-comparison adjustment."""
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda item: item[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_value) in enumerate(indexed):
        value = min(1.0, p_value * (m - rank))
        running_max = max(running_max, value)
        adjusted[orig_idx] = running_max
    return adjusted


def _pct_improvement(base_mean: float, g_mean: float) -> float | None:
    if base_mean <= 0.0:
        return None
    return (base_mean - g_mean) / base_mean * 100.0


def per_cell_comparisons(
    runs: list[BenchmarkRunResult],
    metrics: tuple[str, ...] = METRICS,
) -> list[PerCellComparison]:
    """Compare Arm G against each baseline within each (app, scenario) cell."""
    by_key = {
        (run.config_label, run.app_name, run.scenario, run.seed): run
        for run in runs
    }
    baselines = sorted(
        {run.config_label for run in runs if run.config_label != ARM_G}
    )
    seeds = sorted({run.seed for run in runs})
    rows: list[dict[str, object]] = []
    for metric in metrics:
        for app_name in ("fastapi", "express"):
            for scenario in ("S1", "S2", "S3", "S4"):
                family_indices: list[int] = []
                for baseline in baselines:
                    g_values: list[float] = []
                    base_values: list[float] = []
                    deltas: list[float] = []
                    for seed in seeds:
                        g_run = by_key.get((ARM_G, app_name, scenario, seed))
                        b_run = by_key.get((baseline, app_name, scenario, seed))
                        if g_run is None or b_run is None:
                            continue
                        g_value = float(getattr(g_run, metric))
                        b_value = float(getattr(b_run, metric))
                        g_values.append(g_value)
                        base_values.append(b_value)
                        deltas.append(g_value - b_value)
                    if not deltas:
                        continue
                    mean_d, median_d, low, high, p_raw = paired_bootstrap_ci(
                        deltas
                    )
                    rows.append(
                        {
                            "baseline_arm": baseline,
                            "metric": metric,
                            "app_name": app_name,
                            "scenario": scenario,
                            "n_pairs": len(deltas),
                            "mean_delta": mean_d,
                            "median_delta": median_d,
                            "pct_improvement": _pct_improvement(
                                statistics.mean(base_values),
                                statistics.mean(g_values),
                            ),
                            "ci_95_low": low,
                            "ci_95_high": high,
                            "raw_p_value": p_raw,
                        }
                    )
                    family_indices.append(len(rows) - 1)
                adjusted = holm_bonferroni(
                    [float(rows[index]["raw_p_value"]) for index in family_indices]
                )
                for index, p_holm in zip(family_indices, adjusted, strict=True):
                    rows[index]["holm_adjusted_p_value"] = p_holm

    return [
        PerCellComparison(
            baseline_arm=str(row["baseline_arm"]),
            metric=str(row["metric"]),
            app_name=str(row["app_name"]),  # type: ignore[arg-type]
            scenario=str(row["scenario"]),  # type: ignore[arg-type]
            n_pairs=int(row["n_pairs"]),
            mean_delta=round(float(row["mean_delta"]), 6),
            median_delta=round(float(row["median_delta"]), 6),
            pct_improvement=(
                None
                if row["pct_improvement"] is None
                else round(float(row["pct_improvement"]), 4)
            ),
            ci_95_low=round(float(row["ci_95_low"]), 6),
            ci_95_high=round(float(row["ci_95_high"]), 6),
            raw_p_value=round(float(row["raw_p_value"]), 8),
            holm_adjusted_p_value=round(
                float(row["holm_adjusted_p_value"]), 8
            ),
        )
        for row in rows
    ]


def pareto_frontier(runs: list[BenchmarkRunResult]) -> list[ParetoPoint]:
    """Return non-dominated cost/p99 points per (app, scenario)."""
    points: list[ParetoPoint] = []
    for app_name in ("fastapi", "express"):
        for scenario in ("S1", "S2", "S3", "S4"):
            cell_runs = [
                run
                for run in runs
                if run.app_name == app_name and run.scenario == scenario
            ]
            grouped: dict[str, list[BenchmarkRunResult]] = {}
            for run in cell_runs:
                grouped.setdefault(run.config_label, []).append(run)
            candidates = [
                (
                    label,
                    statistics.mean(run.allocated_mem_byte_seconds for run in cell),
                    statistics.mean(run.p99_latency_ms for run in cell),
                )
                for label, cell in grouped.items()
            ]
            for label, cost, p99 in candidates:
                dominated = any(
                    other_cost <= cost
                    and other_p99 <= p99
                    and (other_cost < cost or other_p99 < p99)
                    for other_label, other_cost, other_p99 in candidates
                    if other_label != label
                )
                points.append(
                    ParetoPoint(
                        arm=next(
                            run.arm
                            for run in cell_runs
                            if run.config_label == label
                        ),
                        config_label=label,
                        app_name=app_name,
                        scenario=scenario,
                        allocated_mem_byte_seconds=round(cost, 1),
                        p99_latency_ms=round(p99, 4),
                        dominated=dominated,
                    )
                )
    return points


def write_evidence_bundle(
    runs: list[BenchmarkRunResult],
    output_dir: Path,
    *,
    title: str = "Gate C 40-Run Pilot",
    runs_filename: str = "pilot_runs.csv",
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    modes = sorted({run.execution_mode for run in runs})
    sources = sorted({run.metric_source for run in runs})

    csv_path = output_dir / runs_filename
    fieldnames = list(BenchmarkRunResult.model_fields.keys())
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for run in runs:
            writer.writerow(run.model_dump(mode="json"))

    comparisons = per_cell_comparisons(runs)
    per_cell_path = output_dir / "per_cell_statistics.csv"
    with per_cell_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(PerCellComparison.model_fields.keys())
        )
        writer.writeheader()
        for comparison in comparisons:
            writer.writerow(comparison.model_dump(mode="json"))

    pareto = pareto_frontier(runs)
    pareto_path = output_dir / "pareto_frontier.csv"
    with pareto_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(ParetoPoint.model_fields.keys())
        )
        writer.writeheader()
        for point in pareto:
            writer.writerow(point.model_dump(mode="json"))

    summary = {
        "title": title,
        "execution_modes": modes,
        "metric_sources": sources,
        "total_runs": len(runs),
        "primary_analysis": "per (baseline, metric, app, scenario) cell",
        "multiple_comparisons": "Holm-Bonferroni within metric/app/scenario family",
        "bootstrap": {"n_bootstrap": 10_000, "p_floor": "1/(B+1)"},
        "per_cell": [comparison.model_dump(mode="json") for comparison in comparisons],
        "pareto": [point.model_dump(mode="json") for point in pareto],
    }
    (output_dir / "statistical_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        f"# {title}",
        "",
        f"- **Execution Mode:** `{', '.join(modes)}`",
        f"- **Metric Source:** `{', '.join(sources)}`",
        f"- **Total Runs:** `{len(runs)}`",
        "- **Primary analysis:** per `(baseline, metric, app, scenario)` cell",
        "- **Multiple comparisons:** Holm-Bonferroni within each metric/app/scenario family",
        "",
        "## Per-Cell Statistics",
        "",
        "| Baseline | Metric | App | Scenario | n | Mean delta | 95% CI | Holm p | % Improvement |",
        "|---|---|---|---|---:|---:|---|---:|---:|",
    ]
    for comparison in comparisons:
        improvement = (
            "N/A"
            if comparison.pct_improvement is None
            else f"{comparison.pct_improvement:.2f}%"
        )
        lines.append(
            f"| `{comparison.baseline_arm}` | `{comparison.metric}` | "
            f"{comparison.app_name} | {comparison.scenario} | "
            f"{comparison.n_pairs} | {comparison.mean_delta:.4f} | "
            f"[{comparison.ci_95_low:.4f}, {comparison.ci_95_high:.4f}] | "
            f"{comparison.holm_adjusted_p_value:.6g} | {improvement} |"
        )
    lines.extend(
        [
            "",
            "## Pareto Frontier",
            "",
            "| App | Scenario | Config | Allocated Mem byte-seconds | p99 (ms) | Dominated |",
            "|---|---|---|---:|---:|---|",
        ]
    )
    for point in pareto:
        lines.append(
            f"| {point.app_name} | {point.scenario} | `{point.config_label}` | "
            f"{point.allocated_mem_byte_seconds:.1f} | "
            f"{point.p99_latency_ms:.4f} | {point.dominated} |"
        )
    lines.append("")
    (output_dir / "evaluation_report.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )
