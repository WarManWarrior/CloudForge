"""Gate C calibration, 40-run pilot, and guarded full-matrix CLI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cloudforge.calibration.benchmark import calibrate_benchmark_apps
from cloudforge.evaluation.analysis import write_evidence_bundle
from cloudforge.evaluation.arms import (
    ARM_A_RESOURCES,
    PILOT_APPS,
    PILOT_SCENARIOS,
    PILOT_SEEDS,
    pilot_configs,
)
from cloudforge.evaluation.calibration import dump_summary
from cloudforge.evaluation.harness import run_480_campaign, run_pilot_campaign


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def calibrate(args: argparse.Namespace) -> int:
    root = _repo_root()
    out_dir = Path(args.out)
    calibrate_benchmark_apps(root, out_dir)
    dump_summary(out_dir, out_dir / "summary.json")
    print(f"wrote calibration artifacts to {out_dir}")
    return 0


def pilot(args: argparse.Namespace) -> int:
    calibration_dir = Path(args.calibration_dir)
    out_dir = Path(args.out)
    runs = run_pilot_campaign(calibration_dir)
    write_evidence_bundle(runs, out_dir, title="Gate C 40-Run Pilot")
    metadata = {
        "pilot": {
            "arms": [config.config_label for config in pilot_configs()],
            "apps": list(PILOT_APPS),
            "scenarios": list(PILOT_SCENARIOS),
            "seeds": list(PILOT_SEEDS),
            "runs": len(runs),
        },
        "execution_mode": "calibrated_simulation",
        "metric_source": "simulated_samples",
        "arm_a_resources": ARM_A_RESOURCES,
        "note": "Pilot only. The 480-run matrix is not authorized until Lead Engineer review.",
    }
    (out_dir / "pilot_metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(runs)} pilot runs to {out_dir}")
    return 0


def full(args: argparse.Namespace) -> int:
    if os.getenv("CLOUDFORGE_GATE_C_FULL_APPROVED") != "1":
        raise SystemExit(
            "Full 480-run matrix is blocked until the 40-run pilot is reviewed; "
            "set CLOUDFORGE_GATE_C_FULL_APPROVED=1 only after approval"
        )
    root = _repo_root()
    runs = run_480_campaign(root / "benchmarks", Path(args.calibration_dir))
    write_evidence_bundle(
        runs,
        Path(args.out),
        title="Gate C Full 480-Run Matrix",
        runs_filename="evidence_480_runs.csv",
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate C evaluation commands")
    sub = parser.add_subparsers(dest="command", required=True)

    calibrate_parser = sub.add_parser("calibrate")
    calibrate_parser.add_argument(
        "--out", default="artifacts/gate_c/calibration"
    )
    calibrate_parser.set_defaults(func=calibrate)

    pilot_parser = sub.add_parser("pilot")
    pilot_parser.add_argument(
        "--calibration-dir", default="artifacts/gate_c/calibration"
    )
    pilot_parser.add_argument("--out", default="artifacts/gate_c/pilot")
    pilot_parser.set_defaults(func=pilot)

    full_parser = sub.add_parser("full")
    full_parser.add_argument(
        "--calibration-dir", default="artifacts/gate_c/calibration"
    )
    full_parser.add_argument("--out", default="artifacts/gate_c/full")
    full_parser.set_defaults(func=full)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
