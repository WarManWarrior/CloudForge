"""Linux cgroups v2 parsing and memory integration helpers."""

from __future__ import annotations

import subprocess


def parse_cpu_stat(raw: str) -> dict[str, int]:
    """Parse /sys/fs/cgroup/cpu.stat key-value pairs."""
    stats: dict[str, int] = {}
    for line in raw.splitlines():
        parts = line.strip().split()
        if len(parts) == 2:
            stats[parts[0]] = int(parts[1])
    return stats


def compute_integrated_memory_byte_seconds(
    samples: list[int],
    m_idle_bytes: int,
    elapsed_seconds: float,
) -> float:
    """Integrate (M(t) - M_idle)+ dt over the observation window (Q-02, Q-38)."""
    if not samples or elapsed_seconds <= 0.0:
        return 0.0
    dt = elapsed_seconds / len(samples)
    return float(sum(max(0, s - m_idle_bytes) * dt for s in samples))


def verify_container_cgroup_v2(cid: str, env: dict[str, str]) -> list[str]:
    """Verify cgroup v2 controllers and readable cpu/memory stat files inside container."""
    proc = subprocess.run(
        [
            "docker",
            "exec",
            cid,
            "sh",
            "-c",
            "cat /sys/fs/cgroup/cgroup.controllers && "
            "test -r /sys/fs/cgroup/cpu.stat && "
            "test -r /sys/fs/cgroup/memory.current && "
            "test -r /sys/fs/cgroup/memory.peak",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    controllers = proc.stdout.strip().split()
    if "cpu" not in controllers or "memory" not in controllers:
        raise RuntimeError(f"Required cgroup v2 controllers missing: {controllers}")
    return controllers


def read_container_cpu_stat(cid: str, env: dict[str, str]) -> dict[str, int]:
    """Read and parse /sys/fs/cgroup/cpu.stat from a running container."""
    proc = subprocess.run(
        ["docker", "exec", cid, "cat", "/sys/fs/cgroup/cpu.stat"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return parse_cpu_stat(proc.stdout)


def read_container_mem_bytes(cid: str, filename: str, env: dict[str, str]) -> int:
    """Read an integer byte counter from /sys/fs/cgroup/<filename>."""
    proc = subprocess.run(
        ["docker", "exec", cid, "cat", f"/sys/fs/cgroup/{filename}"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return int(proc.stdout.strip())
