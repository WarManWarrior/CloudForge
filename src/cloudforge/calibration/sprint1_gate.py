"""Single-producer Sprint 1 Spearman validation gate (ml-calibration)."""

from __future__ import annotations

import hashlib

from scipy.stats import spearmanr

from cloudforge.contracts.models import (
    FrameworkMetricSummary,
    GateManifest,
    RawMeasurementRecord,
    RouteRecord,
    Sprint1GateResult,
)


def _compute_spearman(x: list[float], y: list[float]) -> tuple[float, float]:
    res = spearmanr(x, y, alternative="two-sided")
    rho = float(res.statistic)
    pval = float(res.pvalue)
    return rho, pval


def compute_corpus_hash(manifest: GateManifest) -> str:
    """Compute canonical SHA-256 hash of the frozen gate manifest."""
    return hashlib.sha256(manifest.model_dump_json().encode("utf-8")).hexdigest()


def evaluate_sprint1_gate(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
) -> Sprint1GateResult:
    """Evaluate the Sprint 1 Spearman gate across the frozen 20-route corpus.

    Solely owned by ml-calibration. Produces an immutable Sprint1GateResult.
    """
    route_by_id = {r.route_id: r for r in routes}
    meas_by_id = {m.route_id: m for m in measurements}

    expected_ids = [r.route_id for r in manifest.routes]
    missing_routes = [rid for rid in expected_ids if rid not in route_by_id]
    missing_meas = [rid for rid in expected_ids if rid not in meas_by_id]
    if missing_routes:
        raise ValueError(f"Missing static route records: {missing_routes}")
    if missing_meas:
        raise ValueError(f"Missing empirical measurements: {missing_meas}")

    static_cpu = [route_by_id[rid].static_cpu_score for rid in expected_ids]
    empirical_cpu = [meas_by_id[rid].cpu_seconds_per_request for rid in expected_ids]
    static_mem = [route_by_id[rid].static_mem_score for rid in expected_ids]
    empirical_mem = [meas_by_id[rid].mem_byte_seconds_per_request for rid in expected_ids]

    rho_cpu, p_cpu = _compute_spearman(static_cpu, empirical_cpu)
    rho_mem, p_mem = _compute_spearman(static_mem, empirical_mem)

    per_fw: list[FrameworkMetricSummary] = []
    for fw in ("fastapi", "express"):
        fw_ids = [r.route_id for r in manifest.routes if r.framework == fw]
        if len(fw_ids) >= 2:
            fw_s_cpu = [route_by_id[rid].static_cpu_score for rid in fw_ids]
            fw_e_cpu = [meas_by_id[rid].cpu_seconds_per_request for rid in fw_ids]
            fw_s_mem = [route_by_id[rid].static_mem_score for rid in fw_ids]
            fw_e_mem = [meas_by_id[rid].mem_byte_seconds_per_request for rid in fw_ids]
            f_rho_cpu, f_p_cpu = _compute_spearman(fw_s_cpu, fw_e_cpu)
            f_rho_mem, f_p_mem = _compute_spearman(fw_s_mem, fw_e_mem)
            per_fw.append(
                FrameworkMetricSummary(
                    framework=fw,
                    n_routes=len(fw_ids),
                    spearman_rho_cpu=f_rho_cpu,
                    p_value_cpu=f_p_cpu,
                    spearman_rho_mem_diag=f_rho_mem,
                    p_value_mem_diag=f_p_mem,
                )
            )

    passed = (
        rho_cpu >= manifest.spearman_rho_threshold
        and p_cpu < manifest.p_value_threshold
    )

    return Sprint1GateResult(
        protocol_version=manifest.protocol_version,
        corpus_hash=compute_corpus_hash(manifest),
        n_routes=len(expected_ids),
        spearman_rho_cpu=rho_cpu,
        p_value_cpu=p_cpu,
        rho_threshold=manifest.spearman_rho_threshold,
        p_threshold=manifest.p_value_threshold,
        passed=passed,
        fallback_required=not passed,
        spearman_rho_mem_diag=rho_mem,
        p_value_mem_diag=p_mem,
        per_framework_diagnostics=per_fw,
    )
