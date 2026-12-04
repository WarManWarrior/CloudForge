"""Bootstrap statistics for the Sprint 1 Layer 0 gate.

The gate must test the approved claim ``rho >= 0.60``, not merely ``rho != 0``.
This module provides a paired bootstrap over route measurements, a percentile
95% CI, a one-sided p-value for ``H0: rho <= threshold``, and run-to-run CV.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from scipy.stats import spearmanr

DEFAULT_BOOTSTRAP = 10_000
DEFAULT_SEED = 20261204


@dataclass(frozen=True)
class SpearmanResult:
    rho: float
    p_value_rho0: float
    ci_low: float
    ci_high: float
    p_value_threshold: float
    n_bootstrap: int


def coefficient_of_variation(values: list[float]) -> float:
    """Return stdev/mean, or infinity when undefined."""
    if len(values) < 2:
        return math.inf
    mean = sum(values) / len(values)
    if mean <= 0.0:
        return math.inf
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance) / mean


def median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def bootstrap_spearman(
    x: list[float],
    y: list[float],
    *,
    threshold: float = 0.60,
    n_bootstrap: int = DEFAULT_BOOTSTRAP,
    seed: int = DEFAULT_SEED,
) -> SpearmanResult:
    """Bootstrap Spearman rho and test H0: rho <= threshold."""
    if len(x) != len(y):
        raise ValueError("Spearman inputs must have equal length")
    if len(x) < 3:
        raise ValueError("Spearman inputs must contain at least three pairs")

    point = spearmanr(x, y, alternative="two-sided")
    rho = float(point.statistic)
    if not math.isfinite(rho):
        raise ValueError("Spearman rho is undefined for constant input")

    rng = random.Random(seed)
    n = len(x)
    boot: list[float] = []
    for _ in range(n_bootstrap):
        indices = [rng.randrange(n) for _ in range(n)]
        sample = spearmanr([x[i] for i in indices], [y[i] for i in indices])
        value = float(sample.statistic)
        if math.isfinite(value):
            boot.append(value)
    if len(boot) < max(100, n_bootstrap // 2):
        raise ValueError("too few finite bootstrap samples")

    boot.sort()
    low_index = max(0, int(0.025 * len(boot)))
    high_index = min(len(boot) - 1, int(0.975 * len(boot)) - 1)
    p_threshold = (1 + sum(1 for value in boot if value <= threshold)) / (len(boot) + 1)
    return SpearmanResult(
        rho=rho,
        p_value_rho0=float(point.pvalue),
        ci_low=boot[low_index],
        ci_high=boot[high_index],
        p_value_threshold=p_threshold,
        n_bootstrap=len(boot),
    )
