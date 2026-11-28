"""Unit tests for the ml-calibration Sprint 1 Spearman gate evaluator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.calibration.sprint1_gate import evaluate_sprint1_gate
from cloudforge.contracts.models import GateManifest, RawMeasurementRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_ROOT = REPO_ROOT / "corpus"


def _make_measurements(
    route_ids: list[str], cpu_vals: list[float], mem_vals: list[float]
) -> list[RawMeasurementRecord]:
    out: list[RawMeasurementRecord] = []
    for rid, cpu, mem in zip(route_ids, cpu_vals, mem_vals, strict=True):
        fw, method, path = rid.split(":", 2)
        out.append(
            RawMeasurementRecord(
                route_id=rid,
                framework=fw,  # type: ignore[arg-type]
                method=method,
                path=path,
                container_id="test-cid",
                cgroup_controllers=["cpu", "memory"],
                duration_seconds=10.0,
                total_requests=100,
                http_error_count=0,
                usage_usec_delta=int(cpu * 100 * 1_000_000),
                cpu_seconds_per_request=cpu,
                nr_throttled_delta=0,
                nr_periods_delta=100,
                m_idle_bytes=10_000_000,
                m_peak_bytes=12_000_000,
                mem_delta_peak_bytes=2_000_000,
                mem_byte_seconds_per_request=mem,
                p95_latency_ms=5.0,
            )
        )
    return out


def test_sprint1_gate_passes_on_monotonic_measurements() -> None:
    manifest = GateManifest.model_validate(
        json.loads((CORPUS_ROOT / "gate_manifest.json").read_text(encoding="utf-8"))
    )
    routes = analyze_repository(CORPUS_ROOT)
    by_id = {r.route_id: r for r in routes}
    ids = [r.route_id for r in manifest.routes]
    cpu_vals = [by_id[rid].static_cpu_score * 0.001 for rid in ids]
    mem_vals = [by_id[rid].static_mem_score * 1000.0 for rid in ids]

    result = evaluate_sprint1_gate(manifest, routes, _make_measurements(ids, cpu_vals, mem_vals))
    assert result.passed is True
    assert result.fallback_required is False
    assert result.spearman_rho_cpu >= 0.99
    assert result.p_value_cpu < 0.05
    assert len(result.per_framework_diagnostics) == 2

    with pytest.raises(ValidationError):
        result.passed = False  # type: ignore[misc]


def test_sprint1_gate_fails_on_inverted_measurements() -> None:
    manifest = GateManifest.model_validate(
        json.loads((CORPUS_ROOT / "gate_manifest.json").read_text(encoding="utf-8"))
    )
    routes = analyze_repository(CORPUS_ROOT)
    by_id = {r.route_id: r for r in routes}
    ids = [r.route_id for r in manifest.routes]
    cpu_vals = [1.0 / by_id[rid].static_cpu_score for rid in ids]
    mem_vals = [1000.0 for _ in ids]

    result = evaluate_sprint1_gate(manifest, routes, _make_measurements(ids, cpu_vals, mem_vals))
    assert result.passed is False
    assert result.fallback_required is True
    assert result.spearman_rho_cpu < 0.60
