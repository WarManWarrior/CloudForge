"""Unit tests for cgroup v2 runtime gauge reading."""

from __future__ import annotations

from pathlib import Path

from cloudforge.telemetry.runtime_metrics import read_runtime_metrics


def _write(root: Path, name: str, value: str) -> None:
    (root / name).write_text(value + "\n", encoding="utf-8")


def test_reads_cgroup_v2_usage_and_limits(tmp_path: Path) -> None:
    _write(tmp_path, "cpu.stat", "usage_usec 123456\nnr_periods 10")
    _write(tmp_path, "memory.current", "987654")
    _write(tmp_path, "cpu.max", "200000 100000")
    _write(tmp_path, "memory.max", "1048576")
    metrics = read_runtime_metrics(tmp_path)
    assert metrics.cpu_usage_usec == 123456
    assert metrics.memory_working_set_bytes == 987654
    assert metrics.cpu_quota_cores == 2.0
    assert metrics.memory_limit_bytes == 1048576


def test_missing_or_unlimited_values_are_safe(tmp_path: Path) -> None:
    metrics = read_runtime_metrics(tmp_path)
    assert metrics.cpu_usage_usec == 0
    assert metrics.memory_working_set_bytes == 0
    assert metrics.cpu_quota_cores is None
    assert metrics.memory_limit_bytes is None
    _write(tmp_path, "cpu.max", "max 100000")
    _write(tmp_path, "memory.max", "max")
    metrics = read_runtime_metrics(tmp_path)
    assert metrics.cpu_quota_cores is None
    assert metrics.memory_limit_bytes is None
