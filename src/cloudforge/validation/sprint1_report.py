"""Sprint 1 Validation Report generator owned by research-validation."""

from __future__ import annotations

from cloudforge.calibration.stats import coefficient_of_variation, median
from cloudforge.contracts.models import (
    GateManifest,
    RawMeasurementRecord,
    RouteRecord,
    Sprint1GateResult,
)


def _aggregate(measurements: list[RawMeasurementRecord]):
    grouped: dict[str, list[RawMeasurementRecord]] = {}
    for measurement in measurements:
        grouped.setdefault(measurement.route_id, []).append(measurement)
    return grouped


def generate_sprint1_report(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
    gate_result: Sprint1GateResult,
) -> str:
    """Format the Sprint 1 Layer 0 report without issuing a competing verdict."""
    route_by_id = {route.route_id: route for route in routes}
    grouped = _aggregate(measurements)

    verdict = "PASS" if gate_result.passed else "FAIL"
    validity = "VALID" if gate_result.valid else "INVALID"
    lines = [
        "# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike",
        "",
        f"- **Gate Producer:** `{gate_result.producer}`",
        f"- **Attempt ID:** `{gate_result.attempt_id}`",
        f"- **Git Commit:** `{gate_result.git_commit}`",
        f"- **Analyzer / Scorer Version:** "
        f"`{gate_result.analyzer_version}` / `{gate_result.scorer_version}`",
        f"- **Protocol Version:** `{gate_result.protocol_version}`",
        f"- **Manifest SHA-256:** `{gate_result.manifest_sha256}`",
        f"- **Corpus Sources SHA-256:** `{gate_result.corpus_sources_sha256}`",
        f"- **Static Routes SHA-256:** `{gate_result.static_routes_sha256}`",
        f"- **Raw Measurements SHA-256:** `{gate_result.raw_measurements_sha256}`",
        f"- **Repetitions per Route:** `{gate_result.repetitions}`",
        f"- **Verdict:** **{verdict}** ({validity})",
        "",
        "## 1. Pooled Spearman Gate",
        "",
        f"Routes: `{gate_result.n_routes}` (expected 20; 10 per framework).",
        "",
        "| Metric | Value | Threshold | Status |",
        "|---|---|---|---|",
        (
            f"| CPU Spearman `rho` | `{gate_result.spearman_rho_cpu:.4f}` | "
            f"`>= {gate_result.rho_threshold:.2f}` | "
            f"{'PASS' if gate_result.spearman_rho_cpu >= gate_result.rho_threshold else 'FAIL'} |"
        ),
        (
            f"| CPU bootstrap 95% CI | "
            f"`[{gate_result.ci_low:.4f}, {gate_result.ci_high:.4f}]` | reported | "
            f"{'FRAGILE' if gate_result.fragile else 'clears 0.60'} |"
        ),
        (
            f"| CPU one-sided p (`H0: rho <= 0.60`) | `{gate_result.p_value_cpu:.6g}` | "
            f"`< {gate_result.p_threshold:.2f}` | "
            f"{'PASS' if gate_result.p_value_cpu < gate_result.p_threshold else 'FAIL'} |"
        ),
        (
            f"| CPU p (`rho = 0`, diagnostic) | "
            f"`{gate_result.p_value_cpu_rho0:.6g}` | N/A | Diagnostic |"
        ),
        (
            f"| Memory Spearman `rho` (diagnostic) | "
            f"`{gate_result.spearman_rho_mem_diag:.4f}` | N/A | Diagnostic |"
        ),
        (
            f"| Memory one-sided p (diagnostic) | "
            f"`{gate_result.p_value_mem_diag:.6g}` | N/A | Diagnostic |"
        ),
        (
            f"| Fallback | CPU=`{gate_result.fallback.cpu}` "
            f"Memory=`{gate_result.fallback.memory}` | per-dimension | "
            f"{'fallback required' if gate_result.fallback_required else 'none'} |"
        ),
        "",
        "## 2. Per-Framework Diagnostics",
        "",
        "| Framework | N | CPU `rho` | CPU 95% CI | CPU p (threshold) | Memory `rho` (diag) |",
        "|---|---:|---:|---|---:|---:|",
    ]

    for summary in gate_result.per_framework_diagnostics:
        lines.append(
            f"| `{summary.framework}` | {summary.n_routes} | `{summary.spearman_rho_cpu:.4f}` | "
            f"`[{summary.ci_low:.4f}, {summary.ci_high:.4f}]` | "
            f"`{summary.p_value_cpu:.6g}` | `{summary.spearman_rho_mem_diag:.4f}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Per-Route Static vs. Empirical Measurements",
            "",
            "| Route ID | Tier | Static CPU score (unitless) | `w_cpu_static` (s/req) | "
            "Median CPU (ms/req) | CV | Errors | Throttle | p95 (ms) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for spec in manifest.routes:
        route = route_by_id[spec.route_id]
        records = grouped.get(spec.route_id, [])
        cpu_values = [record.cpu_seconds_per_request for record in records]
        cpu_median = median(cpu_values) if cpu_values else 0.0
        cv = coefficient_of_variation(cpu_values) if len(cpu_values) > 1 else float("inf")
        errors = sum(record.http_error_count for record in records)
        throttles = [
            record.nr_throttled_delta / record.nr_periods_delta
            for record in records
            if record.nr_periods_delta > 0
        ]
        throttle = max(throttles) if throttles else 0.0
        p95 = median([record.p95_latency_ms for record in records]) if records else 0.0
        lines.append(
            f"| `{spec.route_id}` | {spec.complexity_tier} | "
            f"{route.static_cpu_score:.2f} | {route.w_cpu_static:.8f} | "
            f"{cpu_median * 1000:.4f} | {cv:.3f} | {errors} | {throttle:.2%} | {p95:.2f} |"
        )

    if gate_result.failure_reasons:
        lines.extend(["", "## 4. Invalid Attempt Reasons", ""])
        lines.extend(f"- {reason}" for reason in gate_result.failure_reasons)

    lines.append("")
    return "\n".join(lines)
