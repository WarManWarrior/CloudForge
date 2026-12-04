"""Shared synthetic calibration fixtures for Gate C unit tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloudforge.contracts.models import (
    CalibrationArtifact,
    CalibrationBounds,
    CalibrationResult,
    FallbackPlan,
)

ROUTES = ("/health", "/pbkdf2", "/matrix", "/buffer")
MIB = 1024 * 1024

_TESTS_ROOT = Path(__file__).resolve().parent
_UNIT_DIR = _TESTS_ROOT / "unit"
_INTEGRATION_DIR = _TESTS_ROOT / "integration"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Mark suites by directory so CI can select markers instead of -k filters."""
    for item in items:
        path = Path(str(item.path)).resolve()
        if _UNIT_DIR in path.parents:
            item.add_marker(pytest.mark.unit)
        if _INTEGRATION_DIR in path.parents:
            item.add_marker(pytest.mark.integration)


def _artifact(app: str, kind: str) -> CalibrationArtifact:
    route_ids = [f"{app}:GET:{route}" for route in ROUTES]
    w_cpu = {
        f"{app}:GET:/health": 0.0007,
        f"{app}:GET:/pbkdf2": 0.0036,
        f"{app}:GET:/matrix": 0.0025 if kind == "base" else 0.0120,
        f"{app}:GET:/buffer": 0.0030,
    }
    w_mem = {
        f"{app}:GET:/health": 400.0,
        f"{app}:GET:/pbkdf2": 1800.0,
        f"{app}:GET:/matrix": 1200.0,
        f"{app}:GET:/buffer": 45000.0,
    }
    bounds = CalibrationBounds(
        c_max_cpu_cores=2.0,
        m_idle_bytes=35 * MIB,
        m_peak_bytes=100 * MIB,
        c_max_mem_bytes=75 * MIB,
    )
    calibration = CalibrationResult(
        app_name=app,
        framework=app,  # type: ignore[arg-type]
        delta_t_boot_seconds=8.0,
        route_ids=route_ids,
        w_cpu_cal=w_cpu,
        w_mem_cal=w_mem,
        c_max_cpu_cores=2.0,
        c_max_mem_bytes=75 * MIB,
        m_idle_bytes=35 * MIB,
        m_peak_bytes=100 * MIB,
        bounds=bounds,
        used_fallback_priors=True,
        used_fallback_cpu=True,
        used_fallback_mem=True,
        ridge_lambda_cpu=1.0,
        ridge_lambda_mem=1.0,
        cpu_r2_diag=0.9,
        mem_r2_diag=0.9,
    )
    return CalibrationArtifact(
        app_name=app,
        framework=app,
        kind=kind,
        calibration=calibration,
        fallback=FallbackPlan(
            cpu=True,
            memory=True,
            cpu_reason="synthetic",
            memory_reason="synthetic",
        ),
        gate_a_attempt_id="test-gate-a",
        source_commit="test",
        image_digest="sha256:test",
        http_errors=0,
        max_throttle_ratio=0.0,
    )


@pytest.fixture
def calibration_factory():
    def build(app: str = "fastapi", kind: str = "base") -> CalibrationArtifact:
        return _artifact(app, kind)

    return build


@pytest.fixture
def calibration_dir(tmp_path: Path) -> Path:
    output = tmp_path / "calibration"
    output.mkdir()
    for app in ("fastapi", "express"):
        for name, kind in ((app, "base"), (f"{app}_s3", "s3")):
            (output / f"{name}.json").write_text(
                _artifact(app, kind).model_dump_json(indent=2),
                encoding="utf-8",
            )
    return output
