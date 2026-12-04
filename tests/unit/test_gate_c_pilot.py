"""Gate C pilot matrix and execution-mode tests."""

from __future__ import annotations

from pathlib import Path

from cloudforge.evaluation.arms import PILOT_APPS, PILOT_SCENARIOS, PILOT_SEEDS
from cloudforge.evaluation.harness import run_pilot_campaign
from cloudforge.evaluation.live_runner import run_targeted_benchmark


def test_pilot_is_exactly_forty_runs(calibration_dir) -> None:
    runs = run_pilot_campaign(calibration_dir)
    assert len(runs) == 40
    assert {run.config_label for run in runs} == {
        "Arm-G-cloudforge-full",
        "Arm-A-hpa-default",
    }
    assert {(run.app_name, run.scenario, run.seed) for run in runs} == {
        (app, scenario, seed)
        for app in PILOT_APPS
        for scenario in PILOT_SCENARIOS
        for seed in PILOT_SEEDS
    }
    assert all(run.execution_mode == "calibrated_simulation" for run in runs)
    assert all(run.metric_source == "simulated_samples" for run in runs)


def test_no_live_relabel_path() -> None:
    source = Path("src/cloudforge/evaluation/live_runner.py").read_text(encoding="utf-8")
    assert "live_k3d" not in source
    assert "--live-k3d" not in source
    assert "model_copy" not in source


def test_targeted_runner_has_no_live_flag(calibration_dir, tmp_path) -> None:
    import inspect

    signature = inspect.signature(run_targeted_benchmark)
    assert "live_k3d" not in signature.parameters
    assert "live" not in {name.lower() for name in signature.parameters}
