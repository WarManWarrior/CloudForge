"""Typed loader for the single-source-of-truth CloudForge defaults.

The canonical reviewed file is ``config/defaults.yaml`` at the repository root;
an identical copy is bundled inside this package as ``defaults.yaml`` so a
wheel installation can resolve it through ``importlib.resources``. A unit test
keeps the two copies byte-for-byte identical.

``CLOUDFORGE_DEFAULTS`` may point at an alternate YAML file for tests only.
"""

from __future__ import annotations

import os
from functools import lru_cache
from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

_TRAVERSABLE_NAME = "defaults.yaml"


class HoltDefaults(BaseModel):
    model_config = ConfigDict(frozen=True)

    alpha: float
    beta: float
    tau_seconds: float
    warmup_ticks: int


class CalibrationDefaults(BaseModel):
    model_config = ConfigDict(frozen=True)

    ridge_lambda_cpu: float
    ridge_lambda_mem: float
    epsilon_cpu: float
    epsilon_mem: float
    cpu_throttle_threshold: float
    cpu_latency_multiplier: float
    memory_request_headroom: float
    memory_limit_headroom: float
    w_cpu_uniform: float
    w_mem_uniform: float


class AutoscalingDefaults(BaseModel):
    model_config = ConfigDict(frozen=True)

    theta_safety: float
    n_min: int
    n_max: int
    gamma_boot: float
    gamma_cap: float
    scale_down_cooldown_seconds: float
    telemetry_retention_days: int


class Sprint1GateDefaults(BaseModel):
    model_config = ConfigDict(frozen=True)

    n_routes: int
    spearman_rho_threshold: float
    p_value_threshold: float
    alternative: str


class EvaluationDefaults(BaseModel):
    model_config = ConfigDict(frozen=True)

    sla_ms: float
    tau_seconds: float
    max_replicas: int
    service_time_seconds: float
    cpu_seconds_per_request: float
    s3_regression_tick: int


class Defaults(BaseModel):
    """Typed view over ``defaults.yaml``; every key is validated on load."""

    model_config = ConfigDict(frozen=True)

    holt: HoltDefaults
    calibration: CalibrationDefaults
    autoscaling: AutoscalingDefaults
    sprint1_gate: Sprint1GateDefaults
    evaluation: EvaluationDefaults


def _read_text() -> str:
    override = os.getenv("CLOUDFORGE_DEFAULTS")
    if override:
        return Path(override).read_text(encoding="utf-8")
    return resources.files("cloudforge.config").joinpath(_TRAVERSABLE_NAME).read_text(
        encoding="utf-8"
    )


@lru_cache(maxsize=1)
def load_defaults() -> Defaults:
    """Load and validate the frozen defaults. Cached per process."""
    raw = yaml.safe_load(_read_text())
    if not isinstance(raw, dict):
        raise ValueError("defaults.yaml must contain a mapping at the top level")
    return Defaults.model_validate(raw)


def clear_defaults_cache() -> None:
    """Drop the cached defaults; used by tests that point at a temp YAML file."""
    load_defaults.cache_clear()


def package_defaults_path() -> Path:
    """Return the bundled defaults path for diagnostics and packaging tests."""
    return Path(str(resources.files("cloudforge.config").joinpath(_TRAVERSABLE_NAME)))


__all__ = [
    "AutoscalingDefaults",
    "CalibrationDefaults",
    "Defaults",
    "EvaluationDefaults",
    "HoltDefaults",
    "Sprint1GateDefaults",
    "clear_defaults_cache",
    "load_defaults",
    "package_defaults_path",
]
