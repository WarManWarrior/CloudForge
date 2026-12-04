"""Gate C arm-definition tests against Q-14 Revision 2."""

from __future__ import annotations

from cloudforge.evaluation.arms import (
    ARM_A_RESOURCES,
    EXPERIMENT_CONFIGS,
    PILOT_APPS,
    PILOT_SCENARIOS,
    PILOT_SEEDS,
    pilot_configs,
)


def test_twelve_configurations_with_approved_labels() -> None:
    assert len(EXPERIMENT_CONFIGS) == 12
    labels = {config.config_label for config in EXPERIMENT_CONFIGS}
    assert "Arm-A-hpa-default" in labels
    assert {
        f"Arm-B-hpa-cpu{threshold}-min{minimum}"
        for threshold in (40, 50, 60)
        for minimum in (1, 2)
    } <= labels
    assert "Arm-D-holt-uniform" in labels
    assert "Arm-E-calibrated-hpa" in labels
    assert "Arm-A-static-1" not in labels
    assert not any("cpu70" in label or "cpu85" in label for label in labels)


def test_arm_behaviors() -> None:
    by_label = {config.config_label: config for config in EXPERIMENT_CONFIGS}
    assert by_label["Arm-A-hpa-default"].kind == "hpa"
    assert by_label["Arm-A-hpa-default"].hpa_threshold == 0.70
    assert by_label["Arm-B-hpa-cpu40-min1"].hpa_threshold == 0.40
    assert by_label["Arm-B-hpa-cpu60-min2"].min_replicas == 2
    assert by_label["Arm-D-holt-uniform"].uniform_weights is True
    assert by_label["Arm-D-holt-uniform"].calibrated_resources is True
    assert by_label["Arm-E-calibrated-hpa"].kind == "calibrated_hpa"
    assert by_label["Arm-E-calibrated-hpa"].calibrated_resources is True
    assert by_label["Arm-F-cloudforge-no-ewma"].use_ewma is False
    assert by_label["Arm-G-cloudforge-full"].use_ewma is True
    assert by_label["Arm-G-cloudforge-full"].use_admission is True


def test_arm_a_defaults_are_explicit() -> None:
    assert ARM_A_RESOURCES == {
        "requests_cpu_cores": 0.25,
        "limits_cpu_cores": 1.0,
        "requests_memory_bytes": 128 * 1024 * 1024,
        "limits_memory_bytes": 256 * 1024 * 1024,
    }


def test_pilot_slice_is_exactly_forty_runs() -> None:
    assert len(pilot_configs()) == 2
    assert len(PILOT_APPS) * len(PILOT_SCENARIOS) * len(PILOT_SEEDS) * 2 == 40
