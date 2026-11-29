"""Statistical analysis (paired bootstrap + Holm-Bonferroni) and evidence bundle."""

from __future__ import annotations

import csv
import json
import random
import statistics
from pathlib import Path

from cloudforge.contracts.models import ArmComparisonSummary, BenchmarkRunResult


def paired_bootstrap_ci(
    deltas: list[float],
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> tuple[float, float, float, float, float]:
    """Return (mean_delta, median_delta, ci_95_low, ci_95_high, two_sided_p)."""
    if not deltas:
        raise ValueError("Cannot bootstrap empty delta list")
    rng = random.Random(seed)
    n = len(deltas)
    mean_d = statistics.mean(deltas)
    median_d = statistics.median(deltas)

    boot_means: list[float] = []
    for _ in range(n_bootstrap):
        sample = [deltas[rng.randrange(n)] for _ in range(n)]
        boot_means.append(statistics.mean(sample))
    boot_means.sort()
    low_idx = max(0, int(0.025 * n_bootstrap))
    high_idx = min(n_bootstrap - 1, int(0.975 * n_bootstrap))

    # Two-sided bootstrap p-value around 0
    ge_zero = sum(1 for m in boot_means if m >= 0.0) / n_bootstrap
    le_zero = sum(1 for m in boot_means if m <= 0.0) / n_bootstrap
    p_val = min(1.0, 2.0 * min(ge_zero, le_zero))
    return mean_d, median_d, boot_means[low_idx], boot_means[high_idx], p_val


def holm_bonferroni(p_values: list[float]) -> list[float]:
    """Apply Holm-Bonferroni step-down multiple-comparison adjustment."""
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda item: item[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, p * (m - rank))
        running_max = max(running_max, val)
        adjusted[orig_idx] = running_max
    return adjusted


def compare_arm_g_vs_baselines(
    runs: list[BenchmarkRunResult],
    metrics: tuple[str, ...] = ("p95_latency_ms", "sla_violation_rate", "error_5xx_rate"),
) -> list[ArmComparisonSummary]:
    """Compare Arm-G against every baseline arm paired by (app, scenario, seed)."""
    by_key = {
        (r.config_label, r.app_name, r.scenario, r.seed): r for r in runs
    }
    arm_g_label = "Arm-G-cloudforge-full"
    baseline_labels = sorted({r.config_label for r in runs if r.config_label != arm_g_label})

    raw_rows: list[tuple[str, str, float, float, float, float, float, float, int]] = []
    for metric in metrics:
        for base_label in baseline_labels:
            deltas: list[float] = []
            base_vals: list[float] = []
            g_vals: list[float] = []
            for app_name in ("fastapi", "express"):
                for scenario in ("S1", "S2", "S3", "S4"):
                    for seed in sorted({r.seed for r in runs}):
                        g_run = by_key.get((arm_g_label, app_name, scenario, seed))
                        b_run = by_key.get((base_label, app_name, scenario, seed))
                        if g_run is not None and b_run is not None:
                            gv = float(getattr(g_run, metric))
                            bv = float(getattr(b_run, metric))
                            g_vals.append(gv)
                            base_vals.append(bv)
                            # Negative delta = reduction in latency/violations/errors
                            deltas.append(gv - bv)

            mean_d, med_d, lo, hi, p_raw = paired_bootstrap_ci(deltas)
            mean_base = statistics.mean(base_vals) if base_vals else 0.0
            mean_g = statistics.mean(g_vals) if g_vals else 0.0
            pct_imp = ((mean_base - mean_g) / mean_base * 100.0) if mean_base > 0 else 0.0
            raw_rows.append(
                (base_label, metric, mean_d, med_d, pct_imp, lo, hi, p_raw, len(deltas))
            )

    adj_p = holm_bonferroni([row[7] for row in raw_rows])
    return [
        ArmComparisonSummary(
            baseline_arm=row[0],
            metric=row[1],
            mean_delta=round(row[2], 4),
            median_delta=round(row[3], 4),
            pct_improvement=round(row[4], 2),
            ci_95_low=round(row[5], 4),
            ci_95_high=round(row[6], 4),
            raw_p_value=round(row[7], 6),
            holm_adjusted_p_value=round(p_h, 6),
            n_paired_cells=row[8],
        )
        for row, p_h in zip(raw_rows, adj_p, strict=True)
    ]


def write_evidence_bundle(runs: list[BenchmarkRunResult], output_dir: Path) -> None:
    """Write evidence_480_runs.csv, statistical_summary.json, and evaluation_report.md."""
    output_dir.mkdir(parents=True, exist_ok=True)
    modes = sorted({r.execution_mode for r in runs})

    # 1. CSV
    csv_path = output_dir / "evidence_480_runs.csv"
    fieldnames = list(BenchmarkRunResult.model_fields.keys())
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in runs:
            writer.writerow(r.model_dump(mode="json"))

    # 2. Statistical Summary JSON
    comparisons = compare_arm_g_vs_baselines(runs)
    summary_payload = {
        "execution_modes": modes,
        "total_runs": len(runs),
        "comparisons_arm_g_vs_baselines": [c.model_dump(mode="json") for c in comparisons],
    }
    (output_dir / "statistical_summary.json").write_text(
        json.dumps(summary_payload, indent=2), encoding="utf-8"
    )

    # 3. Markdown Report
    lines = [
        "# Sprint 8 Empirical Evaluation Report — 480-Run 7-Arm Campaign",
        "",
        f"- **Execution Mode:** `{', '.join(modes)}`",
        f"- **Total Runs:** `{len(runs)}` (12 configurations × 2 apps × 4 scenarios × 5 seeds)",
        "- **Memory Cost Policy (`Q-37`):** Allocated (`replica_seconds × requests.memory`); "
        "actual `memory.current` efficiency reported alongside.",
        "",
        "## 1. Per-Configuration Summary (Averaged Across Apps, Scenarios & Seeds)",
        "",
        "| Config | Mode | Mean p95 (ms) | Mean SLA Viol | Shed 429 | 5xx Rate | "
        "Replica-s | Mem Eff |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]

    labels = list(dict.fromkeys(r.config_label for r in runs))
    for lbl in labels:
        sub = [r for r in runs if r.config_label == lbl]
        lines.append(
            f"| `{lbl}` | `{sub[0].execution_mode}` | "
            f"{statistics.mean(r.p95_latency_ms for r in sub):.2f} | "
            f"{statistics.mean(r.sla_violation_rate for r in sub):.3f} | "
            f"{statistics.mean(r.shed_429_rate for r in sub):.4f} | "
            f"{statistics.mean(r.error_5xx_rate for r in sub):.4f} | "
            f"{statistics.mean(r.replica_seconds for r in sub):.1f} | "
            f"{statistics.mean(r.mem_utilization_efficiency for r in sub):.3f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Arm-G vs. Baselines (Paired Bootstrap 95% CI & Holm-Bonferroni)",
            "",
            "| Baseline | Metric | Mean Delta | Median Delta | % Improvement | "
            "95% CI | Holm p |",
            "|---|---|---:|---:|---:|---|---:|",
        ]
    )
    for c in comparisons:
        lines.append(
            f"| `{c.baseline_arm}` | `{c.metric}` | {c.mean_delta:.4f} | "
            f"{c.median_delta:.4f} | {c.pct_improvement:.2f}% | "
            f"[{c.ci_95_low:.4f}, {c.ci_95_high:.4f}] | {c.holm_adjusted_p_value:.6g} |"
        )
    lines.append("")
    (output_dir / "evaluation_report.md").write_text("\n".join(lines), encoding="utf-8")
