"""Single-producer Sprint 1 Spearman validation gate (ml-calibration).

Gate A hardening:
- exact corpus shape (20 routes, 10 per framework, unique IDs);
- hardcoded, non-overridable thresholds;
- measurement identity and CPU-unit consistency;
- zero HTTP errors and <=5% CPU throttling;
- five repetitions per route with a CV bound;
- pooled and per-framework rho, bootstrap CI, and a one-sided test of
  ``H0: rho <= 0.60``;
- explicit CPU/memory fallback decisions.

An attempt that fails an integrity assertion is ``valid=False`` and must be
re-run; it must never be converted into a scientific FAIL or a fallback.
"""

from __future__ import annotations

import hashlib
import json

from cloudforge.calibration.stats import (
    bootstrap_spearman,
    coefficient_of_variation,
    median,
)
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FallbackPlan,
    FrameworkMetricSummary,
    GateManifest,
    RawMeasurementRecord,
    RouteRecord,
    Sprint1GateResult,
)

GATE_N_ROUTES = 20
GATE_RHO = 0.60
GATE_ALPHA = 0.05
GATE_THROTTLE = 0.05
GATE_REPETITIONS = 5
GATE_MAX_CV = 0.20
GATE_FRAMEWORK_COUNTS = {"fastapi": 10, "express": 10}


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compute_corpus_hash(manifest: GateManifest) -> str:
    """Canonical SHA-256 of the frozen gate manifest."""
    return _sha256_text(manifest.model_dump_json())


def compute_static_routes_hash(routes: list[RouteRecord]) -> str:
    """Canonical SHA-256 of the static route records."""
    payload = json.dumps(
        [route.model_dump(mode="json") for route in routes],
        sort_keys=True,
        separators=(",", ":"),
    )
    return _sha256_text(payload)


def compute_raw_measurements_hash(measurements: list[RawMeasurementRecord]) -> str:
    """Canonical SHA-256 of the raw measurement records."""
    payload = "\n".join(
        measurement.model_dump_json() for measurement in measurements
    )
    return _sha256_text(payload)


def _invalid_result(
    manifest: GateManifest,
    *,
    attempt_id: str,
    git_commit: str,
    manifest_sha256: str,
    corpus_sources_sha256: str,
    static_routes_sha256: str,
    raw_measurements_sha256: str,
    repetitions: int,
    reasons: list[str],
) -> Sprint1GateResult:
    return Sprint1GateResult(
        protocol_version=manifest.protocol_version,
        attempt_id=attempt_id,
        git_commit=git_commit,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        corpus_hash=manifest_sha256,
        manifest_sha256=manifest_sha256,
        corpus_sources_sha256=corpus_sources_sha256,
        static_routes_sha256=static_routes_sha256,
        raw_measurements_sha256=raw_measurements_sha256,
        n_routes=len(manifest.routes),
        repetitions=repetitions,
        spearman_rho_cpu=0.0,
        p_value_cpu=1.0,
        p_value_cpu_rho0=1.0,
        ci_low=0.0,
        ci_high=0.0,
        cpu_passed=False,
        memory_passed=False,
        fragile=False,
        passed=False,
        fallback_required=False,
        fallback=FallbackPlan(),
        valid=False,
        failure_reasons=reasons,
        spearman_rho_mem_diag=0.0,
        p_value_mem_diag=1.0,
        per_framework_diagnostics=[],
    )


def _validate(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
    *,
    attempt_id: str,
    repetitions: int,
) -> list[str]:
    reasons: list[str] = []

    # Manifest shape and frozen thresholds.
    if manifest.n_routes != GATE_N_ROUTES:
        reasons.append(f"manifest.n_routes must be {GATE_N_ROUTES}")
    if len(manifest.routes) != GATE_N_ROUTES:
        reasons.append(f"manifest must contain exactly {GATE_N_ROUTES} routes")
    if manifest.spearman_rho_threshold != GATE_RHO:
        reasons.append(f"rho threshold must be {GATE_RHO}")
    if manifest.p_value_threshold != GATE_ALPHA:
        reasons.append(f"p-value threshold must be {GATE_ALPHA}")
    if manifest.spearman_alternative != "two-sided":
        reasons.append("Spearman alternative must be two-sided")

    spec_ids = [spec.route_id for spec in manifest.routes]
    if len(set(spec_ids)) != len(spec_ids):
        reasons.append("manifest route IDs are not unique")
    for framework, expected in GATE_FRAMEWORK_COUNTS.items():
        actual = sum(1 for spec in manifest.routes if spec.framework == framework)
        if actual != expected:
            reasons.append(
                f"framework {framework} must have {expected} routes, found {actual}"
            )

    # Static route identity and versions.
    route_ids = [route.route_id for route in routes]
    if len(set(route_ids)) != len(route_ids):
        reasons.append("static route IDs are not unique")
    if set(route_ids) != set(spec_ids):
        reasons.append("static routes do not match the manifest exactly")
    route_by_id = {route.route_id: route for route in routes}
    for spec in manifest.routes:
        route = route_by_id.get(spec.route_id)
        if route is None:
            continue
        if (route.framework, route.method, route.path) != (
            spec.framework,
            spec.method,
            spec.path,
        ):
            reasons.append(f"static identity mismatch for {spec.route_id}")
        if route.analyzer_version != ANALYZER_VERSION:
            reasons.append(f"stale analyzer_version for {spec.route_id}")
        if route.scorer_version != SCORER_VERSION:
            reasons.append(f"stale scorer_version for {spec.route_id}")
        if len(route.ast_hash) != 64:
            reasons.append(f"invalid ast_hash for {spec.route_id}")

    # Measurement count, repetition coverage, identity, quality, and units.
    if repetitions < GATE_REPETITIONS:
        reasons.append(f"repetitions must be at least {GATE_REPETITIONS}")
    grouped: dict[str, list[RawMeasurementRecord]] = {}
    for measurement in measurements:
        grouped.setdefault(measurement.route_id, []).append(measurement)
    if set(grouped) != set(spec_ids):
        reasons.append("measurements do not cover the manifest routes exactly")
    if len(measurements) != GATE_N_ROUTES * repetitions:
        reasons.append(
            f"expected {GATE_N_ROUTES * repetitions} measurements, "
            f"found {len(measurements)}"
        )

    for spec in manifest.routes:
        records = sorted(grouped.get(spec.route_id, []), key=lambda m: m.repetition)
        if len(records) != repetitions:
            reasons.append(
                f"{spec.route_id} has {len(records)} repetitions, expected {repetitions}"
            )
            continue
        if [record.repetition for record in records] != list(range(repetitions)):
            reasons.append(f"{spec.route_id} repetition indexes are not contiguous")
        for record in records:
            where = f"{spec.route_id}#{record.repetition}"
            if record.attempt_id != attempt_id:
                reasons.append(f"{where} belongs to another attempt")
            if (record.framework, record.method, record.path) != (
                spec.framework,
                spec.method,
                spec.path,
            ):
                reasons.append(f"{where} measurement identity mismatch")
            if record.total_requests <= 0:
                reasons.append(f"{where} has no requests")
            if record.http_error_count != 0:
                reasons.append(f"{where} has {record.http_error_count} HTTP errors")
            if record.nr_periods_delta <= 0:
                reasons.append(f"{where} has no CFS periods")
            elif record.nr_throttled_delta / record.nr_periods_delta > GATE_THROTTLE:
                reasons.append(f"{where} exceeds the 5% throttle limit")
            expected_cpu = record.usage_usec_delta / 1_000_000.0 / record.total_requests
            tolerance = max(1e-9, 1e-6 * expected_cpu)
            if abs(record.cpu_seconds_per_request - expected_cpu) > tolerance:
                reasons.append(f"{where} cpu_seconds_per_request is inconsistent")
            if record.m_peak_bytes < record.m_idle_bytes:
                reasons.append(f"{where} m_peak_bytes is below m_idle_bytes")
            if len(record.k6_script_sha256) != 64:
                reasons.append(f"{where} has an invalid k6 script hash")
        cpu_values = [record.cpu_seconds_per_request for record in records]
        if coefficient_of_variation(cpu_values) > GATE_MAX_CV:
            reasons.append(
                f"{spec.route_id} run-to-run CPU CV exceeds {GATE_MAX_CV:.0%}"
            )
    return reasons


def evaluate_sprint1_gate(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
    *,
    attempt_id: str,
    git_commit: str,
    corpus_sources_sha256: str,
    repetitions: int = GATE_REPETITIONS,
) -> Sprint1GateResult:
    """Evaluate the Sprint 1 gate with integrity, repetitions, and bootstrap stats."""
    manifest_sha256 = compute_corpus_hash(manifest)
    static_routes_sha256 = compute_static_routes_hash(routes)
    raw_measurements_sha256 = compute_raw_measurements_hash(measurements)

    reasons = _validate(
        manifest,
        routes,
        measurements,
        attempt_id=attempt_id,
        repetitions=repetitions,
    )
    if reasons:
        return _invalid_result(
            manifest,
            attempt_id=attempt_id,
            git_commit=git_commit,
            manifest_sha256=manifest_sha256,
            corpus_sources_sha256=corpus_sources_sha256,
            static_routes_sha256=static_routes_sha256,
            raw_measurements_sha256=raw_measurements_sha256,
            repetitions=repetitions,
            reasons=reasons,
        )

    grouped: dict[str, list[RawMeasurementRecord]] = {}
    for measurement in measurements:
        grouped.setdefault(measurement.route_id, []).append(measurement)
    route_cpu = {
        spec.route_id: median(
            [record.cpu_seconds_per_request for record in grouped[spec.route_id]]
        )
        for spec in manifest.routes
    }
    route_mem = {
        spec.route_id: median(
            [record.mem_byte_seconds_per_request for record in grouped[spec.route_id]]
        )
        for spec in manifest.routes
    }
    route_by_id = {route.route_id: route for route in routes}

    static_cpu = [route_by_id[spec.route_id].static_cpu_score for spec in manifest.routes]
    empirical_cpu = [route_cpu[spec.route_id] for spec in manifest.routes]
    static_mem = [route_by_id[spec.route_id].static_mem_score for spec in manifest.routes]
    empirical_mem = [route_mem[spec.route_id] for spec in manifest.routes]

    pooled = bootstrap_spearman(static_cpu, empirical_cpu, threshold=GATE_RHO)
    memory = bootstrap_spearman(static_mem, empirical_mem, threshold=GATE_RHO)

    per_framework: list[FrameworkMetricSummary] = []
    for framework in ("fastapi", "express"):
        ids = [
            spec.route_id
            for spec in manifest.routes
            if spec.framework == framework
        ]
        fw_cpu = bootstrap_spearman(
            [route_by_id[rid].static_cpu_score for rid in ids],
            [route_cpu[rid] for rid in ids],
            threshold=GATE_RHO,
        )
        fw_mem = bootstrap_spearman(
            [route_by_id[rid].static_mem_score for rid in ids],
            [route_mem[rid] for rid in ids],
            threshold=GATE_RHO,
        )
        per_framework.append(
            FrameworkMetricSummary(
                framework=framework,
                n_routes=len(ids),
                spearman_rho_cpu=fw_cpu.rho,
                p_value_cpu=fw_cpu.p_value_threshold,
                ci_low=fw_cpu.ci_low,
                ci_high=fw_cpu.ci_high,
                p_value_threshold=GATE_RHO,
                spearman_rho_mem_diag=fw_mem.rho,
                p_value_mem_diag=fw_mem.p_value_threshold,
            )
        )

    cpu_passed = (
        pooled.rho >= GATE_RHO
        and pooled.p_value_threshold < GATE_ALPHA
        and all(summary.spearman_rho_cpu >= GATE_RHO for summary in per_framework)
    )
    memory_passed = (
        memory.rho >= GATE_RHO and memory.p_value_threshold < GATE_ALPHA
    )

    cpu_reason = None if cpu_passed else (
        f"pooled rho={pooled.rho:.4f}, p(threshold)={pooled.p_value_threshold:.6f}, "
        f"per-framework={[round(item.spearman_rho_cpu, 4) for item in per_framework]}"
    )
    memory_reason = None if memory_passed else (
        f"memory rho={memory.rho:.4f}, p(threshold)={memory.p_value_threshold:.6f}"
    )
    fallback = FallbackPlan(
        cpu=not cpu_passed,
        memory=not memory_passed,
        cpu_reason=cpu_reason,
        memory_reason=memory_reason,
    )

    return Sprint1GateResult(
        protocol_version=manifest.protocol_version,
        attempt_id=attempt_id,
        git_commit=git_commit,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        corpus_hash=manifest_sha256,
        manifest_sha256=manifest_sha256,
        corpus_sources_sha256=corpus_sources_sha256,
        static_routes_sha256=static_routes_sha256,
        raw_measurements_sha256=raw_measurements_sha256,
        n_routes=len(manifest.routes),
        repetitions=repetitions,
        spearman_rho_cpu=pooled.rho,
        p_value_cpu=pooled.p_value_threshold,
        p_value_cpu_rho0=pooled.p_value_rho0,
        ci_low=pooled.ci_low,
        ci_high=pooled.ci_high,
        cpu_passed=cpu_passed,
        memory_passed=memory_passed,
        fragile=pooled.ci_low <= GATE_RHO,
        passed=cpu_passed,
        fallback_required=fallback.cpu or fallback.memory,
        fallback=fallback,
        valid=True,
        failure_reasons=[],
        spearman_rho_mem_diag=memory.rho,
        p_value_mem_diag=memory.p_value_threshold,
        per_framework_diagnostics=per_framework,
    )
