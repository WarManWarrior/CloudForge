"""Gate C calibration and S3 wiring tests (no Docker)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloudforge.evaluation.arms import get_config
from cloudforge.evaluation.calibration import load_calibrations
from cloudforge.evaluation.harness import _weights_at, simulate_single_run


def test_simulation_uses_calibration_and_never_oracle_weights(
    calibration_factory,
) -> None:
    source = Path("src/cloudforge/evaluation/harness.py").read_text(encoding="utf-8")
    assert "true_w_" not in source
    result = simulate_single_run(
        get_config("Arm-G-cloudforge-full"),
        "fastapi",
        "S2",
        101,
        calibration_factory("fastapi", "base"),
        calibration_factory("fastapi", "s3"),
        calibration_sha256="a" * 64,
    )
    assert result.execution_mode == "calibrated_simulation"
    assert result.metric_source == "simulated_samples"
    assert result.calibration_artifact_sha256 == "a" * 64
    assert result.p99_latency_ms != pytest.approx(result.p95_latency_ms * 1.35)
    assert result.latency_sample_count > 0


def test_s3_weights_switch_at_tick_five(calibration_factory) -> None:
    base = calibration_factory("fastapi", "base")
    s3 = calibration_factory("fastapi", "s3")
    route_ids = list(base.calibration.route_ids)
    before_cpu, _, _ = _weights_at(
        get_config("Arm-G-cloudforge-full"), base, s3, "S3", 4, route_ids=route_ids
    )
    after_cpu, _, changed = _weights_at(
        get_config("Arm-G-cloudforge-full"), base, s3, "S3", 5, route_ids=route_ids
    )
    assert before_cpu["fastapi:GET:/matrix"] == 0.0025
    assert after_cpu["fastapi:GET:/matrix"] == 0.0120
    assert changed == 1


def test_missing_calibration_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_calibrations(tmp_path)


def test_s3_result_records_regression_tick(calibration_factory) -> None:
    result = simulate_single_run(
        get_config("Arm-G-cloudforge-full"),
        "express",
        "S3",
        202,
        calibration_factory("express", "base"),
        calibration_factory("express", "s3"),
    )
    assert result.s3_regression_tick == 5
    assert result.reprofiled_routes_count == 1
