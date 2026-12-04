"""Gate C metrics-contract tests."""

from __future__ import annotations

from pathlib import Path

from cloudforge.evaluation.arms import get_config
from cloudforge.evaluation.harness import simulate_single_run


def test_real_metric_fields_are_populated(calibration_factory) -> None:
    result = simulate_single_run(
        get_config("Arm-G-cloudforge-full"),
        "fastapi",
        "S2",
        101,
        calibration_factory("fastapi", "base"),
        calibration_factory("fastapi", "s3"),
    )
    assert result.request_count > 0
    assert result.latency_sample_count > 0
    assert result.p50_latency_ms <= result.p95_latency_ms <= result.p99_latency_ms
    assert 0.0 <= result.sla_violation_rate <= 1.0
    assert 0.0 <= result.shed_429_rate <= 1.0
    assert 0.0 <= result.error_5xx_rate <= 1.0
    assert result.oom_kills >= 0
    assert result.memory_peak_bytes > 0
    assert 0.0 <= result.cpu_throttle_ratio <= 1.0
    assert result.allocated_mem_byte_seconds > 0
    assert result.actual_mem_byte_seconds > 0
    assert result.metric_source == "simulated_samples"


def test_no_fabricated_p99_multiplier_in_source() -> None:
    source = Path("src/cloudforge/evaluation/harness.py").read_text(encoding="utf-8")
    assert "p99_est" not in source
    assert "p95_mean *" not in source


def test_hpa_and_uniform_arms_still_produce_metrics(calibration_factory) -> None:
    for label in ("Arm-A-hpa-default", "Arm-D-holt-uniform"):
        result = simulate_single_run(
            get_config(label),
            "express",
            "S3",
            202,
            calibration_factory("express", "base"),
            calibration_factory("express", "s3"),
        )
        assert result.run_id.startswith(label)
        assert result.p99_latency_ms >= result.p95_latency_ms
