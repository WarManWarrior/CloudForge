"""Orthogonal probing schedule generator and matrix identifiability checks."""

from __future__ import annotations

import numpy as np

from cloudforge.contracts.models import OrthogonalStep


def generate_orthogonal_schedule(
    route_ids: list[str],
    concurrency_levels: list[int] | None = None,
    baseline_vus: int = 1,
    duration_seconds: float = 6.0,
) -> list[OrthogonalStep]:
    """Generate m >= k orthogonal probing steps (one target route elevated per step)."""
    if not route_ids:
        raise ValueError("Cannot generate orthogonal schedule for empty route list")
    levels = concurrency_levels or [2, 6]
    steps: list[OrthogonalStep] = []
    idx = 0
    for rid in route_ids:
        for vus in levels:
            steps.append(
                OrthogonalStep(
                    step_index=idx,
                    target_route_id=rid,
                    target_vus=vus,
                    baseline_vus=baseline_vus,
                    duration_seconds=duration_seconds,
                )
            )
            idx += 1
    return steps


def check_matrix_identifiability(
    matrix: list[list[float]] | list[list[int]],
    max_condition_number: float = 1e6,
) -> tuple[int, float, bool]:
    """Return (rank, condition_number, is_identifiable) for observation matrix X."""
    arr = np.asarray(matrix, dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        return 0, float("inf"), False
    m, k = arr.shape
    rank = int(np.linalg.matrix_rank(arr))
    cond = float(np.linalg.cond(arr)) if rank == k else float("inf")
    is_identifiable = m >= k and rank == k and cond < max_condition_number
    return rank, cond, is_identifiable
