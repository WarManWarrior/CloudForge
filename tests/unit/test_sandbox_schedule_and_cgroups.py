"""Unit tests for Stage 3a orthogonal schedule, cgroup v2 parsing, and Q-12 NetworkPolicy."""

from __future__ import annotations

import yaml

from cloudforge.sandbox.cgroups import (
    compute_integrated_memory_byte_seconds,
    parse_cpu_stat,
)
from cloudforge.sandbox.isolation import generate_sandbox_network_policy
from cloudforge.sandbox.schedule import (
    check_matrix_identifiability,
    generate_orthogonal_schedule,
)


def test_orthogonal_schedule_and_identifiability() -> None:
    routes = ["fastapi:GET:/health", "fastapi:GET:/matrix", "fastapi:GET:/crypto"]
    schedule = generate_orthogonal_schedule(routes, concurrency_levels=[2, 6], baseline_vus=1)
    assert len(schedule) == 6

    # Synthetic orthogonal observations: target route gets 100*vus, others get 20
    x_mat: list[list[float]] = []
    for step in schedule:
        row = [
            (100.0 * step.target_vus) if rid == step.target_route_id else 20.0
            for rid in routes
        ]
        x_mat.append(row)

    rank, cond, ok = check_matrix_identifiability(x_mat)
    assert rank == 3
    assert cond < 100.0
    assert ok is True


def test_collinear_matrix_rejected() -> None:
    collinear = [
        [10.0, 20.0],
        [20.0, 40.0],
        [30.0, 60.0],
    ]
    rank, _, ok = check_matrix_identifiability(collinear)
    assert rank == 1
    assert ok is False


def test_cpu_stat_and_memory_integration() -> None:
    raw = "usage_usec 1250000\nuser_usec 1000000\nnr_periods 50\nnr_throttled 2\n"
    parsed = parse_cpu_stat(raw)
    assert parsed["usage_usec"] == 1_250_000
    assert parsed["nr_throttled"] == 2

    integrated = compute_integrated_memory_byte_seconds(
        samples=[120_000_000, 140_000_000, 100_000_000],
        m_idle_bytes=100_000_000,
        elapsed_seconds=3.0,
    )
    assert integrated == 60_000_000.0


def test_q12_network_policy_renders_valid_yaml() -> None:
    netpol = generate_sandbox_network_policy(namespace="cloudforge-sandbox")
    assert "169.254.169.254" in netpol
    assert "egress: []" in netpol
    parsed = yaml.safe_load(netpol)
    assert parsed["kind"] == "NetworkPolicy"
    assert parsed["spec"]["egress"] == []
    assert parsed["metadata"]["namespace"] == "cloudforge-sandbox"
