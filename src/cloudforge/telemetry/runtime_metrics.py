"""Read the workload's own cgroup v2 runtime gauges for Prometheus export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CGROUP_ROOT = Path("/sys/fs/cgroup")


@dataclass(frozen=True)
class RuntimeMetrics:
    cpu_usage_usec: int = 0
    memory_working_set_bytes: int = 0
    cpu_quota_cores: float | None = None
    memory_limit_bytes: int | None = None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None


def _read_usage_usec(root: Path) -> int:
    text = _read_text(root / "cpu.stat")
    if not text:
        return 0
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "usage_usec":
            try:
                return int(parts[1])
            except ValueError:
                return 0
    return 0


def _read_int(path: Path) -> int | None:
    text = _read_text(path)
    if not text or text == "max":
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _read_cpu_quota_cores(root: Path) -> float | None:
    text = _read_text(root / "cpu.max")
    if not text:
        return None
    parts = text.split()
    if len(parts) != 2 or parts[0] == "max":
        return None
    try:
        quota = float(parts[0])
        period = float(parts[1])
    except ValueError:
        return None
    if quota <= 0.0 or period <= 0.0:
        return None
    return quota / period


def read_runtime_metrics(root: Path = CGROUP_ROOT) -> RuntimeMetrics:
    """Return cgroup v2 usage and limits; zeroes when cgroup files are absent."""
    return RuntimeMetrics(
        cpu_usage_usec=_read_usage_usec(root),
        memory_working_set_bytes=_read_int(root / "memory.current") or 0,
        cpu_quota_cores=_read_cpu_quota_cores(root),
        memory_limit_bytes=_read_int(root / "memory.max"),
    )
