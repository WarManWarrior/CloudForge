"""Per-route isolated Docker + cgroup v2 + k6 profiler (sandbox-profiler)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from cloudforge.contracts.models import CorpusRouteSpec, GateManifest, RawMeasurementRecord

_IMAGE_TAGS = {
    "fastapi": "cloudforge-corpus-fastapi:sprint1",
    "express": "cloudforge-corpus-express:sprint1",
}
_CONTAINER_PORTS = {
    "fastapi": 8000,
    "express": 3000,
}


def _docker_env() -> dict[str, str]:
    env = os.environ.copy()
    user_profile = env.get("USERPROFILE", "")
    if user_profile and "DOCKER_CONFIG" not in env:
        env["DOCKER_CONFIG"] = str(Path(user_profile) / ".docker-cloudforge")
    return env


def _run(cmd: list[str], env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    url = f"http://127.0.0.1:{port}/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise TimeoutError(f"Container failed health check on {url}")


def _verify_cgroup_v2(cid: str, env: dict[str, str]) -> list[str]:
    out = _run(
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
    )
    controllers = out.strip().split()
    if "cpu" not in controllers or "memory" not in controllers:
        raise RuntimeError(f"Required cgroup v2 controllers missing: {controllers}")
    return controllers


def _read_cpu_stat(cid: str, env: dict[str, str]) -> dict[str, int]:
    raw = _run(["docker", "exec", cid, "cat", "/sys/fs/cgroup/cpu.stat"], env=env)
    stats: dict[str, int] = {}
    for line in raw.splitlines():
        parts = line.strip().split()
        if len(parts) == 2:
            stats[parts[0]] = int(parts[1])
    return stats


def _read_mem_bytes(cid: str, filename: str, env: dict[str, str]) -> int:
    raw = _run(["docker", "exec", cid, "cat", f"/sys/fs/cgroup/{filename}"], env=env)
    return int(raw.strip())


def build_corpus_images(corpus_root: Path, image_tag_suffix: str = "sprint1") -> dict[str, str]:
    """Build FastAPI and Express corpus Docker images and return tag map."""
    env = _docker_env()
    tags = {
        "fastapi": f"cloudforge-corpus-fastapi:{image_tag_suffix}",
        "express": f"cloudforge-corpus-express:{image_tag_suffix}",
    }
    for fw, subdir in (("fastapi", "fastapi_app"), ("express", "express_app")):
        app_dir = corpus_root / subdir
        _run(["docker", "build", "-t", tags[fw], str(app_dir)], env=env)
    return tags


def profile_single_route(
    spec: CorpusRouteSpec,
    k6_script: Path,
    duration_seconds: int = 10,
    vus: int = 4,
    image_tags: dict[str, str] | None = None,
) -> RawMeasurementRecord:
    """Launch a fresh container for `spec`, measure M_idle, run k6, and collect cgroup v2 stats."""
    env = _docker_env()
    port = _free_port()
    cport = _CONTAINER_PORTS[spec.framework]
    tags = image_tags or _IMAGE_TAGS
    cid = _run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--cgroupns=private",
            "--cpus=2",
            "--memory=512m",
            "-p",
            f"127.0.0.1:{port}:{cport}",
            tags[spec.framework],
        ],
        env=env,
    )
    try:
        controllers = _verify_cgroup_v2(cid, env)
        _wait_for_health(port)

        # Measure M_idle over a 3-second baseline window before load.
        idle_samples: list[int] = []
        for _ in range(3):
            idle_samples.append(_read_mem_bytes(cid, "memory.current", env))
            time.sleep(1.0)
        m_idle = int(sum(idle_samples) / len(idle_samples))

        cpu_start = _read_cpu_stat(cid, env)
        mem_samples: list[int] = []
        stop_event = threading.Event()

        def sample_memory() -> None:
            while not stop_event.is_set():
                try:
                    mem_samples.append(_read_mem_bytes(cid, "memory.current", env))
                except Exception:
                    break
                stop_event.wait(1.0)

        sampler = threading.Thread(target=sample_memory, daemon=True)
        sampler.start()

        with tempfile.TemporaryDirectory() as tmpdir:
            summary_path = Path(tmpdir) / "k6_summary.json"
            k6_env = env.copy()
            k6_env["TARGET_URL"] = f"http://127.0.0.1:{port}{spec.path}"
            k6_env["HTTP_METHOD"] = spec.method
            k6_env["K6_VUS"] = str(vus)
            k6_env["K6_DURATION"] = f"{duration_seconds}s"

            t0 = time.monotonic()
            _run(
                [
                    "k6",
                    "run",
                    "--quiet",
                    "--summary-export",
                    str(summary_path),
                    str(k6_script),
                ],
                env=k6_env,
            )
            elapsed = time.monotonic() - t0
            stop_event.set()
            sampler.join(timeout=3.0)

            summary = json.loads(summary_path.read_text(encoding="utf-8"))

        cpu_end = _read_cpu_stat(cid, env)
        m_peak = _read_mem_bytes(cid, "memory.peak", env)

        metrics = summary.get("metrics", {})
        total_reqs = int(metrics.get("http_reqs", {}).get("count", 0))
        if total_reqs <= 0:
            raise RuntimeError(f"k6 reported 0 requests for {spec.route_id}")
        failed_reqs = int(metrics.get("http_req_failed", {}).get("passes", 0))
        p95_ms = float(metrics.get("http_req_duration", {}).get("p(95)", 0.0))

        usage_delta = max(0, cpu_end.get("usage_usec", 0) - cpu_start.get("usage_usec", 0))
        nr_throttled_delta = max(
            0, cpu_end.get("nr_throttled", 0) - cpu_start.get("nr_throttled", 0)
        )
        nr_periods_delta = max(0, cpu_end.get("nr_periods", 0) - cpu_start.get("nr_periods", 0))

        cpu_sec_per_req = (usage_delta / 1_000_000.0) / total_reqs

        dt = elapsed / max(1, len(mem_samples))
        integrated_mem_bs = sum(max(0, m - m_idle) * dt for m in mem_samples)
        mem_bs_per_req = integrated_mem_bs / total_reqs

        return RawMeasurementRecord(
            route_id=spec.route_id,
            framework=spec.framework,
            method=spec.method,
            path=spec.path,
            container_id=cid[:12],
            cgroup_controllers=controllers,
            duration_seconds=round(elapsed, 3),
            total_requests=total_reqs,
            http_error_count=failed_reqs,
            usage_usec_delta=usage_delta,
            cpu_seconds_per_request=cpu_sec_per_req,
            nr_throttled_delta=nr_throttled_delta,
            nr_periods_delta=nr_periods_delta,
            m_idle_bytes=m_idle,
            m_peak_bytes=m_peak,
            mem_delta_peak_bytes=max(0, m_peak - m_idle),
            mem_byte_seconds_per_request=mem_bs_per_req,
            p95_latency_ms=p95_ms,
        )
    finally:
        subprocess.run(["docker", "rm", "-f", cid], env=env, capture_output=True)


def profile_corpus(
    manifest: GateManifest,
    corpus_root: Path,
    duration_seconds: int = 10,
    vus: int = 4,
    k6_script: Path | None = None,
    image_tag_suffix: str = "sprint1",
) -> list[RawMeasurementRecord]:
    """Build corpus images and profile each route in a fresh container."""
    tags = build_corpus_images(corpus_root, image_tag_suffix=image_tag_suffix)
    script = k6_script or (corpus_root / "k6" / "probe_route.js")
    results: list[RawMeasurementRecord] = []
    for idx, spec in enumerate(manifest.routes, start=1):
        print(f"[{idx}/{len(manifest.routes)}] Profiling {spec.route_id} ...", flush=True)
        rec = profile_single_route(
            spec,
            script,
            duration_seconds=duration_seconds,
            vus=vus,
            image_tags=tags,
        )
        print(
            f"    reqs={rec.total_requests} err={rec.http_error_count} "
            f"cpu={rec.cpu_seconds_per_request * 1000:.4f} ms/req "
            f"p95={rec.p95_latency_ms:.2f} ms",
            flush=True,
        )
        results.append(rec)
    return results
