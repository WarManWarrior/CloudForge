"""Stage 3a isolated sandbox runner (sandbox-profiler ownership)."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

from cloudforge.contracts.models import (
    CapacityProbePoint,
    ObservationWindow,
    OrthogonalStep,
    RouteRecord,
    SandboxCalibrationDataset,
)
from cloudforge.sandbox.cgroups import (
    compute_integrated_memory_byte_seconds,
    read_container_cpu_stat,
    read_container_mem_bytes,
    verify_container_cgroup_v2,
)
from cloudforge.sandbox.isolation import ensure_isolated_docker_network
from cloudforge.sandbox.schedule import generate_orthogonal_schedule

_REDACTIONS = (
    re.compile(
        r"(?i)\b(DATABASE_URL|REDIS_URL|MONGO_URI|MONGO_URL|API_KEY|PASSWORD|PASSWD|TOKEN|SECRET|PRIVATE_KEY|CREDENTIAL)\s*[=:]\s*\S+"
    ),
    re.compile(r"https?://[^:\s/@]+:[^@\s]+@"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
)


class SandboxBootError(RuntimeError):
    """A sandbox container failed to become ready; carries a redacted diagnostic."""

    def __init__(
        self,
        message: str,
        *,
        container_name: str,
        probe_path: str,
        timeout_seconds: float,
        diagnostic: str,
    ) -> None:
        super().__init__(message)
        self.container_name = container_name
        self.probe_path = probe_path
        self.timeout_seconds = timeout_seconds
        self.diagnostic = diagnostic


def redact_startup_diagnostic(text: str) -> str:
    """Remove credentials/URLs from captured startup logs before persistence."""
    redacted = text
    for pattern in _REDACTIONS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted[-16_000:]


def _capture_container_diagnostic(container_name: str, env: dict[str, str]) -> str:
    try:
        proc = subprocess.run(
            ["docker", "logs", "--tail", "200", container_name],
            env=env,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return f"docker logs unavailable: {type(exc).__name__}"
    return redact_startup_diagnostic((proc.stdout or "") + (proc.stderr or ""))


def _docker_env() -> dict[str, str]:
    env = os.environ.copy()
    if env.get("DOCKER_HOST"):
        raise RuntimeError("DOCKER_HOST overrides are not allowed for sandbox execution")
    if env.get("DOCKER_CONTEXT") not in (None, "", "default"):
        raise RuntimeError("Only the Docker default context is allowed for sandbox execution")
    user_profile = env.get("USERPROFILE", "")
    if "DOCKER_CONFIG" not in env:
        if user_profile:
            env["DOCKER_CONFIG"] = str(Path(user_profile) / ".docker-cloudforge")
        else:
            env["DOCKER_CONFIG"] = env.get(
                "CLOUDFORGE_DOCKER_CONFIG", "/tmp/cloudforge-docker-config"
            )
    return env


def validate_local_docker_context(env: dict[str, str] | None = None) -> str:
    """Fail closed unless Docker uses its default local Unix socket context."""
    run_env = env or _docker_env()
    context = subprocess.run(
        ["docker", "context", "show"],
        env=run_env,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    ).stdout.strip()
    if context != "default":
        raise RuntimeError(f"Refusing non-default Docker context {context!r}")
    endpoint = subprocess.run(
        [
            "docker",
            "context",
            "inspect",
            "default",
            "--format",
            "{{.Endpoints.docker.Host}}",
        ],
        env=run_env,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    ).stdout.strip()
    if endpoint not in {"unix:///var/run/docker.sock", "unix:///run/docker.sock"}:
        raise RuntimeError(
            f"Refusing Docker endpoint {endpoint!r}; expected a local Unix socket"
        )
    return endpoint


def build_image_in_context(
    *,
    image_tag: str,
    context_dir: Path,
    dockerfile: Path,
    timeout_seconds: int = 600,
) -> None:
    """Build an image only from a guarded local context using argv (never a shell)."""
    from cloudforge.compiler.emit import ensure_build_context
    from cloudforge.sanitize import validate_image_tag

    validate_image_tag(image_tag)
    context_dir = Path(context_dir).resolve()
    dockerfile = Path(dockerfile).resolve()
    if context_dir not in dockerfile.parents:
        raise ValueError("Dockerfile must reside inside the build context")
    ensure_build_context(context_dir)
    run_guarded_docker_command(
        [
            "build",
            "--tag",
            image_tag,
            "--file",
            str(dockerfile),
            str(context_dir),
        ],
        timeout_seconds=timeout_seconds,
    )


def run_guarded_docker_command(
    args: list[str], *, timeout_seconds: int = 120
) -> subprocess.CompletedProcess[str]:
    env = _docker_env()
    validate_local_docker_context(env)
    docker_dir = Path(env["DOCKER_CONFIG"])
    docker_dir.mkdir(parents=True, exist_ok=True)
    try:
        docker_dir.chmod(0o700)
    except OSError:
        pass
    return subprocess.run(
        ["docker", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=True,
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_probe_sibling(
    container_name: str,
    container_port: int,
    probe_path: str,
    network_name: str,
    t_create: float,
    env: dict[str, str],
    timeout_s: float = 20.0,
) -> float:
    """Poll container readiness from inside the isolated network via sibling alpine."""
    url = f"http://{container_name}:{container_port}{probe_path}"
    deadline = t_create + timeout_s
    while time.monotonic() < deadline:
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                network_name,
                "alpine",
                "wget",
                "-q",
                "-T",
                "1",
                "--spider",
                url,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            return max(0.0, time.monotonic() - t_create)
        time.sleep(0.2)
    diagnostic = _capture_container_diagnostic(container_name, env)
    raise SandboxBootError(
        f"Sandbox container failed sibling readiness probe at {url}",
        container_name=container_name,
        probe_path=probe_path,
        timeout_seconds=timeout_s,
        diagnostic=diagnostic,
    )


def _start_isolated_container(
    image_tag: str,
    container_name: str,
    network_name: str,
    host_port: int,
    container_port: int,
    cpus: float,
    memory_limit: str,
    env: dict[str, str],
) -> str:
    proc = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container_name,
            "--network",
            network_name,
            "--cgroupns=private",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--cpus={cpus}",
            f"--memory={memory_limit}",
            "-p",
            f"127.0.0.1:{host_port}:{container_port}",
            image_tag,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _measure_m_idle(cid: str, env: dict[str, str], seconds: int = 3) -> int:
    samples: list[int] = []
    for _ in range(max(1, seconds)):
        samples.append(read_container_mem_bytes(cid, "memory.current", env))
        time.sleep(1.0)
    return int(sum(samples) / len(samples))


def _run_k6_window(
    cid: str,
    routes: list[RouteRecord],
    route_payloads: dict[str, str],
    step: OrthogonalStep,
    base_url: str,
    k6_script: Path,
    m_idle: int,
    env: dict[str, str],
    use_sibling_k6: bool,
    network_name: str,
) -> ObservationWindow:
    route_objs = [
        {
            "route_id": r.route_id,
            "method": r.method,
            "url": f"{base_url}{r.path}",
            "payload": route_payloads.get(r.route_id, "{}"),
        }
        for r in routes
    ]
    target_idx = next(
        i for i, r in enumerate(routes) if r.route_id == step.target_route_id
    )

    cpu_start = read_container_cpu_stat(cid, env)
    mem_samples: list[int] = []
    stop_event = threading.Event()

    def sample_memory() -> None:
        while not stop_event.is_set():
            try:
                mem_samples.append(read_container_mem_bytes(cid, "memory.current", env))
            except Exception:
                break
            stop_event.wait(1.0)

    sampler = threading.Thread(target=sample_memory, daemon=True)
    sampler.start()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        summary_path = tmp_path / "summary.json"
        if use_sibling_k6:
            script_copy = tmp_path / "orthogonal_probe.js"
            script_copy.write_text(k6_script.read_text(encoding="utf-8"), encoding="utf-8")
            script_copy.chmod(0o644)
            tmp_path.chmod(0o777)
            cmd = [
                "docker",
                "run",
                "--rm",
                "--network",
                network_name,
                "-v",
                f"{tmp_path}:/scripts",
                "-e",
                f"ROUTES_JSON={json.dumps(route_objs)}",
                "-e",
                f"TARGET_INDEX={target_idx}",
                "-e",
                f"TARGET_VUS={step.target_vus}",
                "-e",
                f"BASELINE_VUS={step.baseline_vus}",
                "-e",
                f"K6_DURATION={int(step.duration_seconds)}s",
                "grafana/k6",
                "run",
                "--quiet",
                "--summary-export",
                "/scripts/summary.json",
                "/scripts/orthogonal_probe.js",
            ]
            run_env = env
        else:
            run_env = env.copy()
            run_env["ROUTES_JSON"] = json.dumps(route_objs)
            run_env["TARGET_INDEX"] = str(target_idx)
            run_env["TARGET_VUS"] = str(step.target_vus)
            run_env["BASELINE_VUS"] = str(step.baseline_vus)
            run_env["K6_DURATION"] = f"{int(step.duration_seconds)}s"
            cmd = [
                "k6",
                "run",
                "--quiet",
                "--summary-export",
                str(summary_path),
                str(k6_script),
            ]

        t0 = time.monotonic()
        try:
            subprocess.run(cmd, env=run_env, capture_output=True, text=True, check=True)
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                f"k6 window failed ({exc.returncode}): {exc.stderr.strip()}"
            ) from exc
        elapsed = time.monotonic() - t0
        stop_event.set()
        sampler.join(timeout=3.0)

        summary = json.loads(summary_path.read_text(encoding="utf-8"))

    cpu_end = read_container_cpu_stat(cid, env)
    m_peak = read_container_mem_bytes(cid, "memory.peak", env)
    metrics = summary.get("metrics", {})

    counts: dict[str, int] = {}
    rates: dict[str, float] = {}
    for idx, r in enumerate(routes):
        cnt = int(metrics.get(f"route_reqs_{idx}", {}).get("count", 0))
        counts[r.route_id] = cnt
        rates[r.route_id] = cnt / elapsed if elapsed > 0 else 0.0

    usage_delta = max(0, cpu_end.get("usage_usec", 0) - cpu_start.get("usage_usec", 0))
    nr_throttled_delta = max(
        0, cpu_end.get("nr_throttled", 0) - cpu_start.get("nr_throttled", 0)
    )
    nr_periods_delta = max(0, cpu_end.get("nr_periods", 0) - cpu_start.get("nr_periods", 0))
    throttle_ratio = (nr_throttled_delta / nr_periods_delta) if nr_periods_delta > 0 else 0.0
    cpu_cores = (usage_delta / 1_000_000.0) / elapsed if elapsed > 0 else 0.0
    y_mem = compute_integrated_memory_byte_seconds(mem_samples, m_idle, elapsed)

    return ObservationWindow(
        step_index=step.step_index,
        route_rates_rps=rates,
        route_request_counts=counts,
        duration_seconds=round(elapsed, 3),
        usage_usec_delta=usage_delta,
        cpu_cores_observed=cpu_cores,
        nr_throttled_delta=nr_throttled_delta,
        nr_periods_delta=nr_periods_delta,
        throttle_ratio=throttle_ratio,
        m_idle_bytes=m_idle,
        mem_samples_bytes=mem_samples,
        m_peak_bytes=m_peak,
        y_mem_byte_seconds=y_mem,
        p95_latency_ms=float(metrics.get("http_req_duration", {}).get("p(95)", 0.0)),
        http_error_count=int(metrics.get("http_req_failed", {}).get("passes", 0)),
    )


def run_sandbox_profiling(
    image_tag: str,
    app_name: str,
    framework: Literal["fastapi", "flask", "express"],
    routes: list[RouteRecord],
    probe_path: str,
    k6_script: Path,
    container_port: int = 8000,
    route_payloads: dict[str, str] | None = None,
    concurrency_levels: list[int] | None = None,
    baseline_vus: int = 1,
    window_duration_seconds: float = 5.0,
    cpus: float = 2.0,
    capacity_cfs_quota_cores: float = 0.5,
    capacity_vus_levels: list[int] | None = None,
    network_name: str = "cloudforge-sandbox-isolated",
) -> SandboxCalibrationDataset:
    """Execute Stage 3a isolated sandbox profiling and return SandboxCalibrationDataset."""
    env = _docker_env()
    validate_local_docker_context(env)
    isolation_ok = ensure_isolated_docker_network(network_name, env=env)
    payloads = route_payloads or {}
    schedule = generate_orthogonal_schedule(
        [r.route_id for r in routes],
        concurrency_levels=concurrency_levels or [2, 6],
        baseline_vus=baseline_vus,
        duration_seconds=window_duration_seconds,
    )

    # Container 1: Cold-start timer, M_idle, and orthogonal probing (clean M_peak).
    port = _free_port()
    cname = f"cf-sbx-{uuid.uuid4().hex[:8]}"
    t_create = time.monotonic()
    cid = _start_isolated_container(
        image_tag=image_tag,
        container_name=cname,
        network_name=network_name,
        host_port=port,
        container_port=container_port,
        cpus=cpus,
        memory_limit="512m",
        env=env,
    )
    use_sibling_k6 = True
    try:
        verify_container_cgroup_v2(cid, env)
        delta_t_boot = _wait_for_probe_sibling(
            cname, container_port, probe_path, network_name, t_create, env, timeout_s=25.0
        )
        base_url = f"http://{cname}:{container_port}"

        m_idle = _measure_m_idle(cid, env, seconds=3)
        windows: list[ObservationWindow] = []
        for step in schedule:
            win = _run_k6_window(
                cid=cid,
                routes=routes,
                route_payloads=payloads,
                step=step,
                base_url=base_url,
                k6_script=k6_script,
                m_idle=m_idle,
                env=env,
                use_sibling_k6=use_sibling_k6,
                network_name=network_name,
            )
            windows.append(win)
        m_peak_orthogonal = read_container_mem_bytes(cid, "memory.peak", env)
    finally:
        subprocess.run(["docker", "rm", "-f", cid], env=env, capture_output=True)

    # Container 2: Separate fresh container for CFS-quota capacity sweep (Q-05).
    cap_probes: list[CapacityProbePoint] = []
    cap_vus = capacity_vus_levels or [1, 4, 8]
    heavy_route = max(routes, key=lambda r: r.static_cpu_score)
    cap_port = _free_port()
    cap_cname = f"cf-cap-{uuid.uuid4().hex[:8]}"
    cap_cid = _start_isolated_container(
        image_tag=image_tag,
        container_name=cap_cname,
        network_name=network_name,
        host_port=cap_port,
        container_port=container_port,
        cpus=capacity_cfs_quota_cores,
        memory_limit="512m",
        env=env,
    )
    try:
        verify_container_cgroup_v2(cap_cid, env)
        _wait_for_probe_sibling(
            cap_cname,
            container_port,
            probe_path,
            network_name,
            time.monotonic(),
            env,
            timeout_s=20.0,
        )
        cap_base_url = f"http://{cap_cname}:{container_port}"

        cap_idle = _measure_m_idle(cap_cid, env, seconds=2)
        baseline_p95: float | None = None
        for idx, vus in enumerate(cap_vus):
            win = _run_k6_window(
                cid=cap_cid,
                routes=[heavy_route],
                route_payloads=payloads,
                step=OrthogonalStep(
                    step_index=idx,
                    target_route_id=heavy_route.route_id,
                    target_vus=vus,
                    baseline_vus=0,
                    duration_seconds=4.0,
                ),
                base_url=cap_base_url,
                k6_script=k6_script,
                m_idle=cap_idle,
                env=env,
                use_sibling_k6=use_sibling_k6,
                network_name=network_name,
            )
            if baseline_p95 is None:
                baseline_p95 = max(0.01, win.p95_latency_ms)
            cap_probes.append(
                CapacityProbePoint(
                    cfs_cpu_quota_cores=capacity_cfs_quota_cores,
                    concurrency_vus=vus,
                    observed_cpu_cores=win.cpu_cores_observed,
                    throttle_ratio=win.throttle_ratio,
                    p95_latency_ms=win.p95_latency_ms,
                    baseline_p95_ms=baseline_p95,
                    m_peak_bytes=win.m_peak_bytes,
                )
            )
    finally:
        subprocess.run(["docker", "rm", "-f", cap_cid], env=env, capture_output=True)

    ordered_ids = [r.route_id for r in routes]
    x_cpu = [[w.route_rates_rps[rid] for rid in ordered_ids] for w in windows]
    x_mem = [[w.route_request_counts[rid] for rid in ordered_ids] for w in windows]
    y_cpu = [w.cpu_cores_observed for w in windows]
    y_mem = [w.y_mem_byte_seconds for w in windows]

    return SandboxCalibrationDataset(
        app_name=app_name,
        framework=framework,
        probe_path=probe_path,
        delta_t_boot_seconds=delta_t_boot,
        route_ids=ordered_ids,
        X_cpu_rates=x_cpu,
        X_mem_counts=x_mem,
        y_cpu_cores=y_cpu,
        y_mem_byte_seconds=y_mem,
        m_idle_bytes=m_idle,
        m_peak_bytes=m_peak_orthogonal,
        windows=windows,
        capacity_probes=cap_probes,
        egress_isolation_verified=isolation_ok,
    )
