"""Targeted calibrated-simulation runner (no live relabeling)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from cloudforge.evaluation.arms import get_config
from cloudforge.evaluation.calibration import (
    artifact_sha256,
    load_calibrations,
)
from cloudforge.evaluation.harness import simulate_single_run


def run_targeted_benchmark(
    repo_root: Path,
    arm_label: str,
    scenario: Literal["S1", "S2", "S3", "S4"],
    app_name: Literal["fastapi", "express"],
    seed: int = 101,
    *,
    calibration_dir: Path | None = None,
) -> None:
    """Run one calibrated-simulation cell; never relabels simulation as live."""
    cfg = get_config(arm_label)
    directory = calibration_dir or (
        repo_root / "artifacts" / "gate_c" / "calibration"
    )
    calibrations = load_calibrations(directory)
    result = simulate_single_run(
        cfg,
        app_name,
        scenario,
        seed,
        calibrations[app_name],
        calibrations[f"{app_name}_s3"],
        calibration_sha256=artifact_sha256(directory / f"{app_name}.json"),
    )
    print(result.model_dump_json(indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="Targeted calibrated-simulation runner")
    parser.add_argument("--arm", default="Arm-G-cloudforge-full")
    parser.add_argument("--scenario", choices=["S1", "S2", "S3", "S4"], default="S2")
    parser.add_argument("--app", choices=["fastapi", "express"], default="fastapi")
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument(
        "--calibration-dir", default="artifacts/gate_c/calibration"
    )
    args = parser.parse_args()
    run_targeted_benchmark(
        Path(__file__).resolve().parents[3],
        args.arm,
        args.scenario,
        args.app,
        args.seed,
        calibration_dir=Path(args.calibration_dir),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
