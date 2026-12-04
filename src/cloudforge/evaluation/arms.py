"""Approved 7-arm / 12-configuration definitions (Q-14 Revision 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ArmKind = Literal[
    "hpa",
    "calibrated_hpa",
    "keda_rate",
    "holt_uniform",
    "cloudforge",
]

# Arm A's exact uncalibrated developer guesses, recorded in pilot metadata.
ARM_A_RESOURCES = {
    "requests_cpu_cores": 0.25,
    "limits_cpu_cores": 1.0,
    "requests_memory_bytes": 128 * 1024 * 1024,
    "limits_memory_bytes": 256 * 1024 * 1024,
}


@dataclass(frozen=True)
class ArmConfig:
    arm: str
    config_label: str
    kind: ArmKind
    hpa_threshold: float = 0.70
    min_replicas: int = 1
    use_ewma: bool = False
    use_admission: bool = False
    calibrated_resources: bool = False
    uniform_weights: bool = False


EXPERIMENT_CONFIGS: tuple[ArmConfig, ...] = (
    ArmConfig("Arm-A", "Arm-A-hpa-default", "hpa"),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu40-min1", "hpa", hpa_threshold=0.40, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu40-min2", "hpa", hpa_threshold=0.40, min_replicas=2),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu50-min1", "hpa", hpa_threshold=0.50, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu50-min2", "hpa", hpa_threshold=0.50, min_replicas=2),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu60-min1", "hpa", hpa_threshold=0.60, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu60-min2", "hpa", hpa_threshold=0.60, min_replicas=2),
    ArmConfig("Arm-C", "Arm-C-keda-rate", "keda_rate"),
    ArmConfig(
        "Arm-D",
        "Arm-D-holt-uniform",
        "holt_uniform",
        calibrated_resources=True,
        uniform_weights=True,
    ),
    ArmConfig(
        "Arm-E",
        "Arm-E-calibrated-hpa",
        "calibrated_hpa",
        calibrated_resources=True,
    ),
    ArmConfig(
        "Arm-F",
        "Arm-F-cloudforge-no-ewma",
        "cloudforge",
        calibrated_resources=True,
    ),
    ArmConfig(
        "Arm-G",
        "Arm-G-cloudforge-full",
        "cloudforge",
        calibrated_resources=True,
        use_ewma=True,
        use_admission=True,
    ),
)

PILOT_ARM_LABELS = ("Arm-G-cloudforge-full", "Arm-A-hpa-default")
PILOT_APPS = ("fastapi", "express")
PILOT_SCENARIOS = ("S2", "S3")
PILOT_SEEDS = (101, 202, 303, 404, 505)


def get_config(label: str) -> ArmConfig:
    for config in EXPERIMENT_CONFIGS:
        if config.config_label == label:
            return config
    available = [config.config_label for config in EXPERIMENT_CONFIGS]
    raise ValueError(f"Unknown config_label {label!r}; choose from {available}")


def pilot_configs() -> tuple[ArmConfig, ...]:
    return tuple(
        config
        for config in EXPERIMENT_CONFIGS
        if config.config_label in PILOT_ARM_LABELS
    )
