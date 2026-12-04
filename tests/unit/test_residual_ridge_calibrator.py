"""Unit tests for Stage 3b Prior-Centered Residual Ridge Calibrator."""

from __future__ import annotations

import math

import pytest

from cloudforge.calibration.calibrator import calibrate_from_sandbox, derive_c_max_cpu
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CapacityProbePoint,
    FeatureTrace,
    RouteRecord,
    SandboxCalibrationDataset,
)


def _route(rid: str, w_cpu: float, w_mem: float) -> RouteRecord:
    fw, method, path = rid.split(":", 2)
    return RouteRecord(
        route_id=rid,
        framework=fw,  # type: ignore[arg-type]
        method=method,
        path=path,
        handler_name="h",
        source_file="app.py",
        ast_hash="a" * 64,
        static_cpu_score=w_cpu / 0.0005,
        static_mem_score=w_mem / 1024.0,
        w_cpu_static=w_cpu,
        w_mem_static=w_mem,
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
    )


def test_residual_ridge_shrinks_toward_prior_and_clamps_to_epsilon() -> None:
    routes = [
        _route("fastapi:GET:/a", w_cpu=0.002, w_mem=2048.0),
        _route("fastapi:GET:/unobserved", w_cpu=0.005, w_mem=4096.0),
    ]
    # Second column is all zeros: standard ridge would shrink to 0, residual ridge keeps prior!
    dataset = SandboxCalibrationDataset(
        app_name="demo",
        framework="fastapi",
        probe_path="/a",
        delta_t_boot_seconds=1.5,
        route_ids=["fastapi:GET:/a", "fastapi:GET:/unobserved"],
        X_cpu_rates=[[100.0, 0.0], [200.0, 0.0]],
        X_mem_counts=[[500, 0], [1000, 0]],
        y_cpu_cores=[0.0001, 0.0001],  # forces negative residual -> clamps to epsilon_cpu
        y_mem_byte_seconds=[10.0, 10.0],  # forces negative residual -> clamps to epsilon_mem
        m_idle_bytes=30_000_000,
        m_peak_bytes=50_000_000,
        windows=[],
        capacity_probes=[
            CapacityProbePoint(
                cfs_cpu_quota_cores=0.5,
                concurrency_vus=2,
                observed_cpu_cores=0.42,
                throttle_ratio=0.02,
                p95_latency_ms=12.0,
                baseline_p95_ms=10.0,
                m_peak_bytes=50_000_000,
            )
        ],
    )

    with pytest.warns(RuntimeWarning, match="Ill-conditioned"):
        res = calibrate_from_sandbox(
            dataset,
            routes,
            ridge_lambda_cpu=1.0,
            ridge_lambda_mem=1.0,
            epsilon_cpu=1e-5,
            epsilon_mem=64.0,
        )

    assert res.w_cpu_cal["fastapi:GET:/unobserved"] == pytest.approx(0.005)
    assert res.w_mem_cal["fastapi:GET:/unobserved"] == pytest.approx(4096.0)
    assert res.w_cpu_cal["fastapi:GET:/a"] == pytest.approx(1e-5)
    assert res.w_mem_cal["fastapi:GET:/a"] == pytest.approx(64.0)
    assert res.c_max_mem_bytes == math.ceil(1.15 * (50_000_000 - 30_000_000))


def test_uniform_fallback_priors_work_without_route_records() -> None:
    dataset = SandboxCalibrationDataset(
        app_name="fallback-app",
        framework="express",
        probe_path="/health",
        delta_t_boot_seconds=1.2,
        route_ids=["express:GET:/health", "express:GET:/work"],
        X_cpu_rates=[[200.0, 20.0], [20.0, 200.0]],
        X_mem_counts=[[1000, 100], [100, 1000]],
        y_cpu_cores=[0.08, 0.80],
        y_mem_byte_seconds=[500_000.0, 5_000_000.0],
        m_idle_bytes=20_000_000,
        m_peak_bytes=40_000_000,
        windows=[],
        capacity_probes=[
            CapacityProbePoint(
                cfs_cpu_quota_cores=1.0,
                concurrency_vus=4,
                observed_cpu_cores=0.90,
                throttle_ratio=0.01,
                p95_latency_ms=8.0,
                baseline_p95_ms=5.0,
                m_peak_bytes=40_000_000,
            )
        ],
    )
    res = calibrate_from_sandbox(dataset, [], used_fallback_priors=True)
    assert res.used_fallback_priors is True
    assert res.w_cpu_cal["express:GET:/work"] > res.w_cpu_cal["express:GET:/health"]


def test_derive_c_max_cpu_thresholds_and_zero_rejection() -> None:
    probes = [
        CapacityProbePoint(
            cfs_cpu_quota_cores=0.5,
            concurrency_vus=1,
            observed_cpu_cores=0.25,
            throttle_ratio=0.01,
            p95_latency_ms=5.0,
            baseline_p95_ms=5.0,
            m_peak_bytes=1000,
        ),
        CapacityProbePoint(
            cfs_cpu_quota_cores=0.5,
            concurrency_vus=4,
            observed_cpu_cores=0.45,
            throttle_ratio=0.04,
            p95_latency_ms=9.5,
            baseline_p95_ms=5.0,
            m_peak_bytes=1000,
        ),
        CapacityProbePoint(
            cfs_cpu_quota_cores=0.5,
            concurrency_vus=8,
            observed_cpu_cores=0.49,
            throttle_ratio=0.12,  # exceeds 5% throttle
            p95_latency_ms=25.0,
            baseline_p95_ms=5.0,
            m_peak_bytes=1000,
        ),
    ]
    assert derive_c_max_cpu(probes) == pytest.approx(0.45)

    with pytest.raises(ValueError, match="non-positive"):
        derive_c_max_cpu(
            [
                CapacityProbePoint(
                    cfs_cpu_quota_cores=0.5,
                    concurrency_vus=1,
                    observed_cpu_cores=0.0,
                    throttle_ratio=0.0,
                    p95_latency_ms=5.0,
                    baseline_p95_ms=5.0,
                    m_peak_bytes=1000,
                )
            ]
        )
