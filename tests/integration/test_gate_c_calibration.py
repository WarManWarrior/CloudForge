"""Validate the four real Gate C Stage 3a/3b calibration artifacts."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloudforge.evaluation.calibration import load_artifact

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
CALIBRATION = REPO_ROOT / "artifacts" / "gate_c" / "calibration"


def test_four_calibration_artifacts_are_real_and_clean() -> None:
    if not CALIBRATION.exists():
        pytest.skip("Gate C calibration artifacts have not been generated")
    names = ("fastapi", "express", "fastapi_s3", "express_s3")
    artifacts = {name: load_artifact(CALIBRATION / f"{name}.json") for name in names}
    for name, artifact in artifacts.items():
        assert artifact.http_errors == 0, name
        assert artifact.max_throttle_ratio <= 0.05, name
        assert artifact.fallback.cpu is True, name
        assert artifact.fallback.memory is True, name
        assert artifact.gate_a_attempt_id
        assert artifact.calibration.w_cpu_cal
        assert artifact.calibration.c_max_cpu_cores > 0.0

    base = artifacts["fastapi"]
    s3 = artifacts["fastapi_s3"]
    route = "fastapi:GET:/matrix"
    assert s3.calibration.w_cpu_cal[route] > base.calibration.w_cpu_cal[route]
    assert artifacts["express_s3"].calibration.w_cpu_cal[
        "express:GET:/matrix"
    ] > artifacts["express"].calibration.w_cpu_cal["express:GET:/matrix"]
