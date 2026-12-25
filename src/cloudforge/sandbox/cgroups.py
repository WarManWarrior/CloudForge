"""Linux cgroups v2 parsing and Docker Engine API measurement helpers.

The runner never uses ``docker exec`` to read cgroup files (the Docker socket
proxy keeps ``EXEC=0``). Instead it reads the daemon's own
``GET /containers/{id}/stats`` view, which reports the same cgroup v2 CPU and
memory counters plus throttling data.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import urllib.error
import urllib.request
from typing import Any


class DockerApiError(RuntimeError):
    """Raised when the Docker Engine API cannot provide stats or info."""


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


class _UnixHTTPConnection(http.client.HTTPConnection):
    """HTTP connection over a local Docker Unix socket."""

    def __init__(self, socket_path: str, timeout: float = 10.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _docker_get_json(path: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    """GET JSON from the Docker Engine API using DOCKER_HOST or local socket."""

    run_env = env or os.environ
    host = (run_env.get("DOCKER_HOST") or "").strip()
    timeout = 10.0
    if not path.startswith("/"):
        path = f"/{path}"
    try:
        if host.startswith(("http://", "https://")):
            base = host.rstrip("/")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{base}{path}", timeout=timeout) as response:
                raw = response.read()
        elif host.startswith("tcp://"):
            url = f"http://{host[len('tcp://'):].rstrip('/')}{path}"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url, timeout=timeout) as response:
                raw = response.read()
        else:
            socket_path = "/var/run/docker.sock"
            if host.startswith("unix://"):
                socket_path = host[len("unix://"):]
            elif host:
                raise DockerApiError(
                    "unsupported DOCKER_HOST for Docker API stats; "
                    "use tcp:// or unix://"
                )
            connection = _UnixHTTPConnection(socket_path, timeout=timeout)
            try:
                connection.request("GET", path, headers={"Host": "localhost"})
                response = connection.getresponse()
                raw = response.read()
                if response.status >= 400:
                    raise DockerApiError(
                        f"Docker API returned {response.status} for {path.split('?')[0]}"
                    )
            finally:
                connection.close()
    except DockerApiError:
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise DockerApiError(
            f"Docker API request failed for {path.split('?')[0]}: {type(exc).__name__}"
        ) from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DockerApiError("Docker API returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise DockerApiError("Docker API returned a non-object JSON payload")
    return payload


def _container_stats(cid: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    return _docker_get_json(
        f"/containers/{cid}/stats?stream=false&one-shot=true", env
    )


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _memory_usage_bytes(memory_stats: dict[str, Any]) -> int:
    """Return cgroup v2 working-set bytes, excluding reclaimable file cache."""

    usage = _as_int(memory_stats.get("usage"))
    stats = memory_stats.get("stats")
    if isinstance(stats, dict):
        inactive_file = _as_int(stats.get("inactive_file"))
        cache = _as_int(stats.get("cache"))
        if inactive_file and usage >= inactive_file:
            usage -= inactive_file
        elif cache and usage >= cache:
            usage -= cache
    return max(0, usage)


def verify_container_cgroup_v2(cid: str, env: dict[str, str]) -> list[str]:
    """Verify the daemon uses cgroups v2 and exposes stats for the container."""

    info = _docker_get_json("/info", env)
    version = str(info.get("CgroupVersion") or "").strip()
    if version and version != "2":
        raise RuntimeError(f"Required cgroup v2 daemon, found cgroup v{version}")
    stats = _container_stats(cid, env)
    if not isinstance(stats.get("cpu_stats"), dict) or not isinstance(
        stats.get("memory_stats"), dict
    ):
        raise RuntimeError("Docker stats response is missing CPU or memory counters")
    return ["cpu", "memory"]


def read_container_cpu_stat(cid: str, env: dict[str, str]) -> dict[str, int]:
    """Return cumulative CPU usage and throttling counters from Docker stats."""

    stats = _container_stats(cid, env)
    cpu = stats.get("cpu_stats")
    if not isinstance(cpu, dict):
        raise DockerApiError("Docker stats response has no cpu_stats")
    cpu_usage = cpu.get("cpu_usage")
    total_usage_ns = _as_int(
        cpu_usage.get("total_usage") if isinstance(cpu_usage, dict) else 0
    )
    throttling = cpu.get("throttling_data")
    throttling = throttling if isinstance(throttling, dict) else {}
    return {
        "usage_usec": total_usage_ns // 1000,
        "nr_throttled": _as_int(throttling.get("throttled_periods")),
        "nr_periods": _as_int(throttling.get("periods")),
    }


def read_container_mem_bytes(cid: str, filename: str, env: dict[str, str]) -> int:
    """Read a memory counter ('memory.current' or 'memory.peak') from Docker stats."""

    stats = _container_stats(cid, env)
    memory = stats.get("memory_stats")
    if not isinstance(memory, dict):
        raise DockerApiError("Docker stats response has no memory_stats")
    current = _memory_usage_bytes(memory)
    if filename == "memory.current":
        return current
    if filename == "memory.peak":
        peak = _as_int(memory.get("max_usage"))
        return max(current, peak)
    raise ValueError(f"unsupported memory counter: {filename}")
