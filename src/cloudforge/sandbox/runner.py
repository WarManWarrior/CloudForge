"""Stage 3a isolated sandbox runner (sandbox-profiler ownership)."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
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
from cloudforge.sandbox.docker_cli import (
    docker_env as _docker_env,
)
from cloudforge.sandbox.docker_cli import (
    run_guarded_docker_command,
    validate_local_docker_context,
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

K6_IMAGE = "grafana/k6"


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
    exit_code = "unknown"
    try:
        inspect_proc = subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{.State.ExitCode}}",
                container_name,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        if inspect_proc.returncode == 0 and inspect_proc.stdout.strip():
            exit_code = inspect_proc.stdout.strip()
    except OSError:
        pass
    try:
        proc = subprocess.run(
            ["docker", "logs", "--tail", "200", container_name],
            env=env,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        logs = f"docker logs unavailable: {type(exc).__name__}"
        return redact_startup_diagnostic(f"Exit code: {exit_code}\nLogs:\n{logs}")
    output = (proc.stdout or "") + (proc.stderr or "")
    return redact_startup_diagnostic(f"Exit code: {exit_code}\nLogs:\n{output}")


def _container_running(container_name: str, env: dict[str, str]) -> bool | None:
    try:
        proc = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Running}}", container_name],
            env=env,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    value = proc.stdout.strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    return None


def build_image_in_context(
    *,
    image_tag: str,
    context_dir: Path,
    dockerfile: Path,
    timeout_seconds: int = 600,
) -> None:
    """Build an image only from a guarded local context using argv (never a shell).

    This trusted path is used for CloudForge-generated Dockerfiles. The same
    pre-build directive/context guard as the untrusted rootless builder is applied
    so a generated artifact can never bypass the approved hard blocks.
    """
    from cloudforge.compiler.emit import ensure_build_context
    from cloudforge.compiler.hadolint_policy import hard_block_reasons
    from cloudforge.sandbox.builder import BuildPolicyError
    from cloudforge.sanitize import validate_image_tag

    validate_image_tag(image_tag)
    context_dir = Path(context_dir).resolve()
    dockerfile = Path(dockerfile).resolve()
    if context_dir not in dockerfile.parents:
        raise ValueError("Dockerfile must reside inside the build context")
    dockerfile_text = dockerfile.read_text(encoding="utf-8-sig", errors="ignore")
    reasons = hard_block_reasons(dockerfile_text, context_dir)
    if reasons:
        raise BuildPolicyError(reasons)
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


def _container_ip(container_name: str, network_name: str, env: dict[str, str]) -> str:
    """Address of a sandbox container on its internal network.

    Docker ignores published ports on an ``--internal`` network, so a runner on
    the host reaches the container through the bridge address.
    """
    proc = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            f'{{{{(index .NetworkSettings.Networks "{network_name}").IPAddress}}}}',
            container_name,
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    try:
        return str(ipaddress.IPv4Address(proc.stdout.strip()))
    except ValueError:
        # A container that has already exited has no address.
        raise SandboxBootError(
            "Sandbox container has no address on the isolated network",
            container_name=container_name,
            probe_path="",
            timeout_seconds=0.0,
            diagnostic=_capture_container_diagnostic(container_name, env),
        ) from None


def _ensure_k6_image(env: dict[str, str]) -> None:
    """Pull k6 before measuring, so a download never lands inside a window."""
    present = subprocess.run(
        ["docker", "image", "inspect", K6_IMAGE], env=env, capture_output=True
    )
    if present.returncode != 0:
        subprocess.run(
            ["docker", "pull", K6_IMAGE], env=env, capture_output=True, text=True, check=True
        )


def _http_status(url: str, timeout: float = 1.0) -> int | None:
    """Perform a direct HTTP probe from the runner without spawning a sibling."""

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=timeout) as response:
            return int(getattr(response, "status", 200))
    except Exception:
        return None


def _wait_for_probe_url(
    url: str,
    container_name: str,
    probe_path: str,
    t_create: float,
    env: dict[str, str],
    timeout_s: float = 20.0,
) -> float:
    """Poll a container's health endpoint from the runner over the sandbox network."""
    deadline = t_create + timeout_s
    while time.monotonic() < deadline:
        if _http_status(url, timeout=1.0) == 200:
            return max(0.0, time.monotonic() - t_create)
        if _container_running(container_name, env) is False:
            break
        time.sleep(0.2)
    diagnostic = _capture_container_diagnostic(container_name, env)
    raise SandboxBootError(
        f"Sandbox container failed readiness probe at {url}",
        container_name=container_name,
        probe_path=probe_path,
        timeout_seconds=timeout_s,
        diagnostic=diagnostic,
    )


def _start_isolated_container(
    image_tag: str,
    container_name: str,
    network_name: str,
    cpus: float,
    memory_limit: str,
    env: dict[str, str],
) -> str:
    command = [
        "docker",
        "run",
        "-d",
        "--name",
        container_name,
        "--network",
        network_name,
        "--cgroupns=private",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--cpus={cpus}",
        f"--memory={memory_limit}",
        image_tag,
    ]
    proc = subprocess.run(
        command,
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


def _warmup_container(
    base_url: str,
    probe_path: str,
    seconds: float,
) -> None:
    """Send steady probe traffic for runtime warmup (JVM JIT, Node, etc.)."""
    if seconds <= 0:
        return
    url = f"{base_url}{probe_path}"
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        _http_status(url, timeout=0.5)
        time.sleep(0.25)


def prepare_sibling_k6_command(
    *,
    network_name: str,
    route_objs: list[dict[str, object]],
    target_idx: int,
    step: OrthogonalStep,
    k6_script_text: str,
    k6_volume: str | None,
    k6_root: Path,
) -> tuple[Path, list[str], Path]:
    """Prepare a sibling k6 run without bind-mounting the runner's private /tmp.

    In Compose the runner's ``/tmp`` is a container tmpfs that the host daemon
    cannot resolve. A shared named volume keeps the script and summary file
    resolvable by both the runner and the sibling k6 container. When no volume is
    configured (host-run tests), a host-resolvable temporary directory is used.

    Returns ``(host_run_dir, docker_command, host_summary_path)``. The caller owns
    cleanup of ``host_run_dir``.
    """
    if k6_volume:
        run_dir = Path(k6_root) / uuid.uuid4().hex[:12]
        run_dir.mkdir(parents=True, exist_ok=True)
        mount_source = k6_volume
        container_dir = f"/scripts/{run_dir.name}"
    else:
        run_dir = Path(tempfile.mkdtemp())
        mount_source = str(run_dir)
        container_dir = "/scripts"
    script_copy = run_dir / "orthogonal_probe.js"
    script_copy.write_text(k6_script_text, encoding="utf-8")
    script_copy.chmod(0o644)
    try:
        run_dir.chmod(0o777)
    except OSError:
        pass
    summary_path = run_dir / "summary.json"
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        network_name,
        "-v",
        f"{mount_source}:/scripts",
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
        K6_IMAGE,
        "run",
        "--quiet",
        "--summary-export",
        f"{container_dir}/summary.json",
        f"{container_dir}/orthogonal_probe.js",
    ]
    return run_dir, cmd, summary_path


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
    k6_volume: str | None = None,
    k6_root: Path | None = None,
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

    resolved_volume = (k6_volume or os.getenv("CLOUDFORGE_K6_VOLUME", "")).strip() or None
    resolved_root = Path(
        k6_root or os.getenv("CLOUDFORGE_K6_ROOT", "/var/lib/cloudforge/k6")
    )

    created_dir: Path
    if use_sibling_k6:
        created_dir, cmd, summary_path = prepare_sibling_k6_command(
            network_name=network_name,
            route_objs=route_objs,
            target_idx=target_idx,
            step=step,
            k6_script_text=k6_script.read_text(encoding="utf-8"),
            k6_volume=resolved_volume,
            k6_root=resolved_root,
        )
        run_env = env
    else:
        created_dir = Path(tempfile.mkdtemp())
        summary_path = created_dir / "summary.json"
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

    try:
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
    finally:
        stop_event.set()
        sampler.join(timeout=3.0)
        shutil.rmtree(created_dir, ignore_errors=True)

    cpu_end = read_container_cpu_stat(cid, env)
    m_peak = max(mem_samples) if mem_samples else 0
    m_peak = max(m_peak, read_container_mem_bytes(cid, "memory.peak", env))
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
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
    ],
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
    k6_volume: str | None = None,
    k6_root: Path | None = None,
    warmup_seconds: float = 0.0,
    use_container_dns: bool = False,
) -> SandboxCalibrationDataset:
    """Execute Stage 3a isolated sandbox profiling and return SandboxCalibrationDataset."""
    env = _docker_env()
    validate_local_docker_context(env)
    isolation_ok = ensure_isolated_docker_network(network_name, env=env)
    # The Compose runner ships k6. A host run without it uses the k6 image instead.
    use_sibling_k6 = not use_container_dns and shutil.which("k6") is None
    if use_sibling_k6:
        _ensure_k6_image(env)
    payloads = route_payloads or {}
    schedule = generate_orthogonal_schedule(
        [r.route_id for r in routes],
        concurrency_levels=concurrency_levels or [2, 6],
        baseline_vus=baseline_vus,
        duration_seconds=window_duration_seconds,
    )

    # Container 1: Cold-start timer, M_idle, and orthogonal probing (clean M_peak).
    cname = f"cf-sbx-{uuid.uuid4().hex[:8]}"
    t_create = time.monotonic()
    cid = _start_isolated_container(
        image_tag=image_tag,
        container_name=cname,
        network_name=network_name,
        cpus=cpus,
        memory_limit="512m",
        env=env,
    )
    try:
        host = cname if use_container_dns else _container_ip(cname, network_name, env)
        base_url = f"http://{host}:{container_port}"
        verify_container_cgroup_v2(cid, env)
        delta_t_boot = _wait_for_probe_url(
            f"{base_url}{probe_path}",
            cname,
            probe_path,
            t_create,
            env,
            timeout_s=25.0,
        )

        _warmup_container(base_url, probe_path, warmup_seconds)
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
                k6_volume=k6_volume,
                k6_root=k6_root,
            )
            windows.append(win)
        m_peak_orthogonal = max(
            [window.m_peak_bytes for window in windows]
            + [read_container_mem_bytes(cid, "memory.peak", env)]
        )
    finally:
        subprocess.run(["docker", "rm", "-f", cid], env=env, capture_output=True)

    # Container 2: Separate fresh container for CFS-quota capacity sweep (Q-05).
    cap_probes: list[CapacityProbePoint] = []
    cap_vus = capacity_vus_levels or [1, 4, 8]
    heavy_route = max(routes, key=lambda r: r.static_cpu_score)
    cap_cname = f"cf-cap-{uuid.uuid4().hex[:8]}"
    cap_cid = _start_isolated_container(
        image_tag=image_tag,
        container_name=cap_cname,
        network_name=network_name,
        cpus=capacity_cfs_quota_cores,
        memory_limit="512m",
        env=env,
    )
    try:
        cap_host = (
            cap_cname if use_container_dns else _container_ip(cap_cname, network_name, env)
        )
        cap_base_url = f"http://{cap_host}:{container_port}"
        verify_container_cgroup_v2(cap_cid, env)
        _wait_for_probe_url(
            f"{cap_base_url}{probe_path}",
            cap_cname,
            probe_path,
            time.monotonic(),
            env,
            timeout_s=20.0,
        )

        _warmup_container(cap_base_url, probe_path, warmup_seconds)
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
                k6_volume=k6_volume,
                k6_root=k6_root,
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
