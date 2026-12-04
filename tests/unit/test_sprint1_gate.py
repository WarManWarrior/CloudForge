"""Gate A unit tests: Sprint 1 integrity, versions, statistics, and fallback."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloudforge.ast_intel.diff_engine import diff_analyses
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.calibration.calibrator import calibrate_from_sandbox
from cloudforge.calibration.sprint1_gate import evaluate_sprint1_gate
from cloudforge.calibration.stats import bootstrap_spearman, coefficient_of_variation
from cloudforge.cli.sprint1 import _attempt_directory
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CapacityProbePoint,
    CorpusRouteSpec,
    FallbackPlan,
    FeatureTrace,
    GateManifest,
    RawMeasurementRecord,
    RouteRecord,
    SandboxCalibrationDataset,
)
from cloudforge.validation.sprint1_report import generate_sprint1_report

REPS = 5


def _specs() -> list[CorpusRouteSpec]:
    specs: list[CorpusRouteSpec] = []
    for framework in ("fastapi", "express"):
        for index in range(10):
            path = f"/r{index}"
            specs.append(
                CorpusRouteSpec(
                    route_id=f"{framework}:GET:{path}",
                    framework=framework,
                    method="GET",
                    path=path,
                    complexity_tier="light",
                    description="synthetic",
                )
            )
    return specs


def _manifest() -> GateManifest:
    return GateManifest(routes=_specs())


def _trace() -> FeatureTrace:
    return FeatureTrace(
        loop_depth_weights=0.0,
        crypto_calls=0,
        sync_serialization_calls=0,
        collection_allocations=0,
        file_buffer_reads=0,
        orm_materializations=0,
        call_graph_depth=0,
    )


def _routes(manifest: GateManifest) -> list[RouteRecord]:
    routes: list[RouteRecord] = []
    for framework in ("fastapi", "express"):
        for index in range(10):
            path = f"/r{index}"
            score = float(index + 1)
            routes.append(
                RouteRecord(
                    route_id=f"{framework}:GET:{path}",
                    framework=framework,
                    method="GET",
                    path=path,
                    handler_name="handler",
                    source_file="app.py",
                    ast_hash="a" * 64,
                    env_keys=[],
                    static_cpu_score=score,
                    static_mem_score=score,
                    w_cpu_static=score * 0.001,
                    w_mem_static=score * 1024.0,
                    feature_trace=_trace(),
                    analyzer_version=ANALYZER_VERSION,
                    scorer_version=SCORER_VERSION,
                )
            )
    return routes


def _measurement(
    route: RouteRecord,
    repetition: int,
    *,
    cpu_scale: float = 0.001,
    mem_scale: float = 1000.0,
    errors: int = 0,
    throttle: float = 0.0,
    cpu_override: float | None = None,
    mem_value: float | None = None,
) -> RawMeasurementRecord:
    cpu = cpu_override if cpu_override is not None else route.static_cpu_score * cpu_scale
    total = 100
    memory = mem_value if mem_value is not None else route.static_mem_score * mem_scale
    return RawMeasurementRecord(
        route_id=route.route_id,
        framework=route.framework,
        method=route.method,
        path=route.path,
        container_id="cid",
        cgroup_controllers=["cpu", "memory"],
        duration_seconds=10.0,
        total_requests=total,
        http_error_count=errors,
        usage_usec_delta=int(cpu * total * 1_000_000),
        cpu_seconds_per_request=cpu,
        nr_throttled_delta=int(100 * throttle),
        nr_periods_delta=100,
        m_idle_bytes=10_000_000,
        m_peak_bytes=12_000_000,
        mem_delta_peak_bytes=2_000_000,
        mem_byte_seconds_per_request=memory,
        p95_latency_ms=5.0,
        attempt_id="attempt-test",
        repetition=repetition,
        vus=2,
        configured_duration_seconds=10.0,
        k6_script_sha256="b" * 64,
        image_digest="sha256:" + "c" * 64,
        host="test-host",
        kernel="test-kernel",
    )


def _measurements(
    routes: list[RouteRecord],
    *,
    errors_on: str | None = None,
    throttle: float = 0.0,
    memory_inverted: bool = False,
) -> list[RawMeasurementRecord]:
    records: list[RawMeasurementRecord] = []
    for route in routes:
        for repetition in range(REPS):
            records.append(
                _measurement(
                    route,
                    repetition,
                    errors=1 if route.route_id == errors_on else 0,
                    throttle=throttle,
                    mem_value=(
                        (21.0 - route.static_mem_score) * 1000.0
                        if memory_inverted
                        else None
                    ),
                )
            )
    return records


def _gate(
    manifest: GateManifest,
    routes: list[RouteRecord],
    measurements: list[RawMeasurementRecord],
    *,
    attempt_id: str = "attempt-test",
):
    return evaluate_sprint1_gate(
        manifest,
        routes,
        measurements,
        attempt_id=attempt_id,
        git_commit="abc1234",
        corpus_sources_sha256="d" * 64,
        repetitions=REPS,
    )


def test_valid_attempt_passes_and_records_versions() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    gate = _gate(manifest, routes, _measurements(routes))

    assert gate.valid is True
    assert gate.passed is True
    assert gate.cpu_passed is True
    assert gate.memory_passed is True
    assert gate.fallback.cpu is False
    assert gate.fallback.memory is False
    assert gate.spearman_rho_cpu > 0.99
    assert gate.p_value_cpu < 0.05
    assert gate.n_routes == 20
    assert gate.repetitions == REPS
    assert gate.analyzer_version == ANALYZER_VERSION
    assert gate.scorer_version == SCORER_VERSION
    assert len(gate.per_framework_diagnostics) == 2


def test_gate_rejects_wrong_route_count() -> None:
    manifest = _manifest().model_copy(update={"n_routes": 19})
    routes = _routes(_manifest())
    gate = _gate(manifest, routes, _measurements(routes))
    assert gate.valid is False
    assert any("n_routes" in reason for reason in gate.failure_reasons)


def test_gate_rejects_duplicate_route_ids() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    routes.append(routes[0])
    gate = _gate(manifest, routes, _measurements(_routes(manifest)))
    assert gate.valid is False
    assert any("not unique" in reason for reason in gate.failure_reasons)


def test_gate_rejects_missing_measurements() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    measurements = _measurements(routes)
    gate = _gate(manifest, routes, measurements[:-1])
    assert gate.valid is False
    assert any("100 measurements" in reason for reason in gate.failure_reasons)


def test_gate_rejects_http_errors() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    gate = _gate(
        manifest,
        routes,
        _measurements(routes, errors_on=routes[0].route_id),
    )
    assert gate.valid is False
    assert any("HTTP errors" in reason for reason in gate.failure_reasons)


def test_gate_rejects_throttling_above_five_percent() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    gate = _gate(manifest, routes, _measurements(routes, throttle=0.06))
    assert gate.valid is False
    assert any("throttle" in reason for reason in gate.failure_reasons)


def test_gate_rejects_cpu_unit_inconsistency() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    measurements = _measurements(routes)
    first = measurements[0].model_copy(
        update={"cpu_seconds_per_request": measurements[0].cpu_seconds_per_request * 1.1}
    )
    measurements[0] = first
    gate = _gate(manifest, routes, measurements)
    assert gate.valid is False
    assert any("inconsistent" in reason for reason in gate.failure_reasons)


def test_gate_rejects_measurement_identity_mismatch() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    measurements = _measurements(routes)
    measurements[0] = measurements[0].model_copy(update={"path": "/wrong"})
    gate = _gate(manifest, routes, measurements)
    assert gate.valid is False
    assert any("identity mismatch" in reason for reason in gate.failure_reasons)


def test_gate_rejects_threshold_tampering() -> None:
    manifest = _manifest().model_copy(update={"spearman_rho_threshold": 0.50})
    routes = _routes(_manifest())
    gate = _gate(manifest, routes, _measurements(routes))
    assert gate.valid is False
    assert any("rho threshold" in reason for reason in gate.failure_reasons)


def test_gate_rejects_stale_scorer_version() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    routes[0] = routes[0].model_copy(update={"scorer_version": "1"})
    gate = _gate(manifest, routes, _measurements(_routes(manifest)))
    assert gate.valid is False
    assert any("stale scorer_version" in reason for reason in gate.failure_reasons)


def test_gate_rejects_excessive_run_to_run_cv() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    measurements: list[RawMeasurementRecord] = []
    for route in routes:
        values = [0.001, 0.001, 0.001, 0.001, 0.01] if route is routes[0] else [0.001] * REPS
        for repetition, cpu in enumerate(values):
            record = _measurement(route, repetition, cpu_override=cpu)
            measurements.append(record)
    gate = _gate(manifest, routes, measurements)
    assert gate.valid is False
    assert any("CV" in reason for reason in gate.failure_reasons)


def test_memory_is_non_blocking_but_sets_memory_fallback() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    gate = _gate(manifest, routes, _measurements(routes, memory_inverted=True))
    assert gate.valid is True
    assert gate.passed is True
    assert gate.cpu_passed is True
    assert gate.memory_passed is False
    assert gate.fallback.cpu is False
    assert gate.fallback.memory is True
    assert gate.fallback_required is True


def test_bootstrap_ci_and_threshold_test() -> None:
    x = list(range(20))
    y = [value + (index % 3) * 0.1 for index, value in enumerate(x)]
    result = bootstrap_spearman(x, y, threshold=0.60)
    assert result.rho > 0.95
    assert result.ci_low > 0.60
    assert result.p_value_threshold < 0.05
    assert result.p_value_rho0 < 0.05
    assert coefficient_of_variation([0.001] * 5) == 0.0


def test_attempt_directory_never_overwrites(tmp_path: Path) -> None:
    first = _attempt_directory(tmp_path, 1, "abcdef1234")
    second = _attempt_directory(tmp_path, 1, "abcdef1234")
    assert first != second
    assert first.is_dir() and second.is_dir()


def test_version_change_reprofiles_every_route(tmp_path: Path) -> None:
    app = tmp_path / "app.py"
    app.write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "@app.get('/a')\n"
        "def a():\n"
        "    return {'a': 1}\n",
        encoding="utf-8",
    )
    base = analyze_repository_full(tmp_path)
    target = base.model_copy(update={"scorer_version": "1"})
    diff = diff_analyses(base, target)
    assert diff.version_changed is True
    assert set(diff.reprofile_route_ids) == {route.route_id for route in base.routes}
    assert diff.unchanged_route_ids == []


def test_calibrator_consumes_per_dimension_fallback() -> None:
    routes = _routes(_manifest())[:2]
    dataset = SandboxCalibrationDataset(
        app_name="synthetic",
        framework="fastapi",
        probe_path="/health",
        delta_t_boot_seconds=1.0,
        route_ids=[route.route_id for route in routes],
        X_cpu_rates=[[1.0, 0.0], [0.0, 1.0]],
        X_mem_counts=[[1, 0], [0, 1]],
        y_cpu_cores=[0.001, 0.001],
        y_mem_byte_seconds=[1024.0, 1024.0],
        m_idle_bytes=10_000_000,
        m_peak_bytes=20_000_000,
        windows=[],
        capacity_probes=[
            CapacityProbePoint(
                cfs_cpu_quota_cores=1.0,
                concurrency_vus=1,
                observed_cpu_cores=0.5,
                throttle_ratio=0.0,
                p95_latency_ms=10.0,
                baseline_p95_ms=10.0,
                m_peak_bytes=20_000_000,
            )
        ],
        egress_isolation_verified=True,
    )
    cpu_fallback = calibrate_from_sandbox(
        dataset, routes, fallback=FallbackPlan(cpu=True, memory=False)
    )
    assert cpu_fallback.used_fallback_cpu is True
    assert cpu_fallback.used_fallback_mem is False
    assert cpu_fallback.used_fallback_priors is True

    mem_fallback = calibrate_from_sandbox(
        dataset, routes, fallback=FallbackPlan(cpu=False, memory=True)
    )
    assert mem_fallback.used_fallback_cpu is False
    assert mem_fallback.used_fallback_mem is True
    assert mem_fallback.used_fallback_priors is True

    gate = _gate(
        _manifest(),
        _routes(_manifest()),
        _measurements(_routes(_manifest()), memory_inverted=True),
    )
    from_gate = calibrate_from_sandbox(dataset, routes, gate_result=gate)
    assert from_gate.used_fallback_cpu is False
    assert from_gate.used_fallback_mem is True

    invalid = _gate(
        _manifest(),
        _routes(_manifest()),
        _measurements(_routes(_manifest()), errors_on="fastapi:GET:/r0"),
    )
    with pytest.raises(ValueError):
        calibrate_from_sandbox(dataset, routes, gate_result=invalid)


def test_report_uses_actual_route_count_and_throttle() -> None:
    manifest = _manifest()
    routes = _routes(manifest)
    measurements = _measurements(routes)
    gate = _gate(manifest, routes, measurements)
    report = generate_sprint1_report(manifest, routes, measurements, gate)
    assert "Routes: `20`" in report
    assert "Throttle" in report
    assert "one-sided p" in report
