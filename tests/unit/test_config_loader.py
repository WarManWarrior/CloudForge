"""Defaults loader tests: single source of truth, typed values, and overrides."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloudforge.compiler.sizing import compute_resource_spec
from cloudforge.config import (
    clear_defaults_cache,
    load_defaults,
    package_defaults_path,
)
from cloudforge.contracts.models import AutoscalerConfig, CalibrationBounds

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_root_and_package_defaults_are_identical() -> None:
    root = (REPO_ROOT / "config" / "defaults.yaml").read_bytes()
    bundled = package_defaults_path().read_bytes()
    assert root == bundled


def test_defaults_are_typed_and_complete() -> None:
    defaults = load_defaults()
    assert defaults.holt.alpha == pytest.approx(0.4)
    assert defaults.calibration.memory_request_headroom == pytest.approx(1.15)
    assert defaults.calibration.memory_limit_headroom == pytest.approx(1.30)
    assert defaults.autoscaling.theta_safety == pytest.approx(0.75)
    assert defaults.evaluation.sla_ms == pytest.approx(50.0)
    assert set(defaults.model_dump()) == {
        "holt",
        "calibration",
        "autoscaling",
        "sprint1_gate",
        "evaluation",
    }


def test_autoscaler_defaults_come_from_yaml() -> None:
    defaults = load_defaults()
    config = AutoscalerConfig()
    assert config.alpha == pytest.approx(defaults.holt.alpha)
    assert config.beta == pytest.approx(defaults.holt.beta)
    assert config.n_min == defaults.autoscaling.n_min
    assert config.n_max == defaults.autoscaling.n_max
    assert config.theta_safety == pytest.approx(defaults.autoscaling.theta_safety)
    assert config.w_cpu_uniform == pytest.approx(defaults.calibration.w_cpu_uniform)
    assert config.w_mem_uniform == pytest.approx(defaults.calibration.w_mem_uniform)


def test_overriding_defaults_changes_sizing(monkeypatch, tmp_path: Path) -> None:
    original = (REPO_ROOT / "config" / "defaults.yaml").read_text(encoding="utf-8")
    mutated = original.replace("memory_request_headroom: 1.15", "memory_request_headroom: 2.0")
    mutated = mutated.replace("memory_limit_headroom: 1.30", "memory_limit_headroom: 3.0")
    override = tmp_path / "defaults.yaml"
    override.write_text(mutated, encoding="utf-8")

    mib = 1024 * 1024
    bounds = CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=100 * mib,
        m_peak_bytes=200 * mib,
        c_max_mem_bytes=150 * mib,
    )
    baseline = compute_resource_spec(bounds)

    monkeypatch.setenv("CLOUDFORGE_DEFAULTS", str(override))
    clear_defaults_cache()
    try:
        changed = compute_resource_spec(bounds)
    finally:
        clear_defaults_cache()

    assert changed.memory_request != baseline.memory_request
    assert changed.memory_limit != baseline.memory_limit
    assert changed.memory_request == "300Mi"
    assert changed.memory_limit == "600Mi"
