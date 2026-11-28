"""Sprint 1 Validation Report generator owned by research-validation."""

from __future__ import annotations

from cloudforge.contracts.models import (
    GateManifest,
    RawMeasurementRecord,
    RouteRecord,
    Sprint1GateResult,
)


def generate_sprint1_report(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
    gate_result: Sprint1GateResult,
) -> str:
    """Format the Sprint 1 Layer 0 report without issuing a competing gate verdict."""
    route_by_id = {r.route_id: r for r in routes}
    meas_by_id = {m.route_id: m for m in measurements}

    verdict_str = "PASS" if gate_result.passed else "FAIL (Fallback Required)"
    lines = [
        "# Sprint 1 Validation Report — Layer 0: AST-to-Cost Spike",
        "",
        f"- **Gate Producer:** `{gate_result.producer}`",
        f"- **Protocol Version:** `{gate_result.protocol_version}`",
        f"- **Corpus Hash:** `{gate_result.corpus_hash}`",
        f"- **Verdict:** **{verdict_str}**",
        "",
        "## 1. Pooled Spearman Gate (N = 20)",
        "",
        "| Metric | Value | Threshold | Status |",
        "|---|---|---|---|",
        (
            f"| CPU Spearman `rho` | `{gate_result.spearman_rho_cpu:.4f}` | "
            f"`>= {gate_result.rho_threshold:.2f}` | "
            f"{'PASS' if gate_result.spearman_rho_cpu >= gate_result.rho_threshold else 'FAIL'} |"
        ),
        (
            f"| CPU `p`-value (two-sided) | `{gate_result.p_value_cpu:.6g}` | "
            f"`< {gate_result.p_threshold:.2f}` | "
            f"{'PASS' if gate_result.p_value_cpu < gate_result.p_threshold else 'FAIL'} |"
        ),
        (
            f"| Memory Spearman `rho` (diagnostic) | "
            f"`{gate_result.spearman_rho_mem_diag:.4f}` | N/A | Diagnostic |"
        ),
        (
            f"| Memory `p`-value (diagnostic) | "
            f"`{gate_result.p_value_mem_diag:.6g}` | N/A | Diagnostic |"
        ),
        "",
        "## 2. Per-Framework Diagnostic Correlation",
        "",
        "| Framework | N | CPU `rho` | CPU `p` | Memory `rho` (diag) | Memory `p` (diag) |",
        "|---|---|---|---|---|---|",
    ]

    for fw in gate_result.per_framework_diagnostics:
        lines.append(
            f"| `{fw.framework}` | {fw.n_routes} | `{fw.spearman_rho_cpu:.4f}` | "
            f"`{fw.p_value_cpu:.6g}` | `{fw.spearman_rho_mem_diag:.4f}` | "
            f"`{fw.p_value_mem_diag:.6g}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Per-Route Static vs. Empirical Measurements",
            "",
            "| Route ID | Tier | Static CPU | Empirical CPU (ms/req) | "
            "Static Mem | Empirical Mem (B·s/req) | Reqs | Errors | p95 (ms) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for spec in manifest.routes:
        r = route_by_id[spec.route_id]
        m = meas_by_id[spec.route_id]
        lines.append(
            f"| `{spec.route_id}` | {spec.complexity_tier} | "
            f"{r.static_cpu_score:.2f} | {m.cpu_seconds_per_request * 1000:.4f} | "
            f"{r.static_mem_score:.2f} | {m.mem_byte_seconds_per_request:.1f} | "
            f"{m.total_requests} | {m.http_error_count} | {m.p95_latency_ms:.2f} |"
        )

    lines.append("")
    return "\n".join(lines)
