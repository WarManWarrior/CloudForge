"""AST weights are used whenever they describe the measured app at least as well."""

from __future__ import annotations

import pytest

from cloudforge.calibration.calibrator import calibrate_from_sandbox, choose_priors
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CapacityProbePoint,
    FeatureTrace,
    RouteRecord,
    SandboxCalibrationDataset,
)

CPU = [0.0005, 0.05]
MEMORY = [3072.0, 76800.0]


def _route(index: int, *, prior_kind: str = "ast") -> RouteRecord:
    return RouteRecord(
        route_id=f"r{index}",
        framework="fastapi",
        method="GET",
        path=f"/r{index}",
        handler_name="handler",
        source_file="app.py",
        ast_hash="a" * 64,
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=CPU[index],
        w_mem_static=MEMORY[index],
        feature_trace=FeatureTrace(
            loop_depth_weights=0.0,
            crypto_calls=0,
            sync_serialization_calls=0,
            collection_allocations=0,
            file_buffer_reads=0,
            orm_materializations=0,
            call_graph_depth=0,
        ),
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        prior_kind=prior_kind,  # type: ignore[arg-type]
    )


def _dataset(cpu: list[float], memory: list[float], windows: int = 4) -> SandboxCalibrationDataset:
    rates = [[2.0, 1.0], [5.0, 1.0], [1.0, 2.0], [1.0, 5.0]][:windows]
    return SandboxCalibrationDataset(
        app_name="app",
        framework="fastapi",
        probe_path="/health",
        delta_t_boot_seconds=1.0,
        route_ids=["r0", "r1"],
        X_cpu_rates=rates,
        X_mem_counts=[[int(value) for value in row] for row in rates],
        y_cpu_cores=[sum(a * b for a, b in zip(row, cpu, strict=True)) for row in rates],
        y_mem_byte_seconds=[sum(a * b for a, b in zip(row, memory, strict=True)) for row in rates],
        m_idle_bytes=30_000_000,
        m_peak_bytes=40_000_000,
        windows=[],
        capacity_probes=[
            CapacityProbePoint(
                cfs_cpu_quota_cores=1.0,
                concurrency_vus=1,
                observed_cpu_cores=0.5,
                throttle_ratio=0.0,
                p95_latency_ms=5.0,
                baseline_p95_ms=5.0,
                m_peak_bytes=40_000_000,
            )
        ],
    )


def test_ast_is_used_when_it_matches_the_measurements() -> None:
    dataset, routes = _dataset(CPU, MEMORY), [_route(0), _route(1)]
    plan = choose_priors(dataset, routes)
    assert (plan.cpu, plan.memory) == (False, False)
    assert "code estimates" in (plan.cpu_reason or "")
    result = calibrate_from_sandbox(dataset, routes, fallback=plan)
    assert result.used_fallback_priors is False
    assert result.w_cpu_cal["r1"] == pytest.approx(CPU[1], rel=0.05)


def test_each_dimension_is_decided_on_its_own() -> None:
    plan = choose_priors(_dataset(CPU, [1024.0, 1024.0]), [_route(0), _route(1)])
    assert (plan.cpu, plan.memory) == (False, True)


def test_uniform_weights_remain_when_there_is_nothing_to_compare() -> None:
    routes = [_route(0, prior_kind="uniform_prior"), _route(1)]
    assert choose_priors(_dataset(CPU, MEMORY), routes).cpu is True
    few = choose_priors(_dataset(CPU, MEMORY, windows=2), [_route(0), _route(1)])
    assert few.cpu and few.memory and "too few" in (few.cpu_reason or "")
