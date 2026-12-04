"""Load Gate C calibration artifacts and Gate A fallback state."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cloudforge.contracts.models import CalibrationArtifact


def load_artifact(path: Path) -> CalibrationArtifact:
    return CalibrationArtifact.model_validate_json(path.read_text(encoding="utf-8"))


def load_calibrations(
    calibration_dir: Path,
) -> dict[str, CalibrationArtifact]:
    required = ("fastapi", "express", "fastapi_s3", "express_s3")
    artifacts: dict[str, CalibrationArtifact] = {}
    for name in required:
        path = calibration_dir / f"{name}.json"
        if not path.exists():
            raise FileNotFoundError(f"missing Gate C calibration artifact: {path}")
        artifacts[name] = load_artifact(path)
    return artifacts


def artifact_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_gate_a_fallback_summary(calibration_dir: Path) -> dict[str, object]:
    artifact = load_artifact(calibration_dir / "fastapi.json")
    return {
        "gate_a_attempt_id": artifact.gate_a_attempt_id,
        "fallback": artifact.fallback.model_dump(),
        "source_commit": artifact.source_commit,
    }


def dump_summary(calibration_dir: Path, output: Path) -> None:
    summary: dict[str, object] = {}
    for name in ("fastapi", "express", "fastapi_s3", "express_s3"):
        path = calibration_dir / f"{name}.json"
        artifact = load_artifact(path)
        summary[name] = {
            "app_name": artifact.app_name,
            "kind": artifact.kind,
            "sha256": artifact_sha256(path),
            "gate_a_attempt_id": artifact.gate_a_attempt_id,
            "fallback": artifact.fallback.model_dump(),
            "http_errors": artifact.http_errors,
            "max_throttle_ratio": artifact.max_throttle_ratio,
            "c_max_cpu_cores": artifact.calibration.c_max_cpu_cores,
            "c_max_mem_bytes": artifact.calibration.c_max_mem_bytes,
            "route_weights_source": artifact.route_weights_source,
        }
    output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
