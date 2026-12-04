"""Gate B live k3d end-to-end smoke (opt-in; not part of PR CI)."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.docker, pytest.mark.k3d]

if os.getenv("CLOUDFORGE_GATE_B") != "1":
    pytest.skip(
        "set CLOUDFORGE_GATE_B=1 to run the live k3d Gate B smoke",
        allow_module_level=True,
    )

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE_B = REPO_ROOT / "config" / "gate_b"
ARTIFACTS = REPO_ROOT / "artifacts" / "gate_b"
CLUSTER = "cloudforge-gateb"
NAMESPACE = "cloudforge-gateb"
ENV = os.environ.copy()
ENV["PATH"] = str(Path.home() / ".local" / "bin") + os.pathsep + ENV.get("PATH", "")
GATE_B_TOKEN = secrets.token_urlsafe(32)


def _tool(name: str) -> bool:
    local = Path.home() / ".local" / "bin" / name
    return local.exists() or shutil.which(name, path=ENV["PATH"]) is not None


def _run(
    command: list[str],
    *,
    timeout: int = 900,
    check: bool = True,
    input_text: str | None = None,
):
    proc = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=ENV,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"command failed ({proc.returncode}): {' '.join(command)}\n"
            f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        )
    return proc


def _kubectl(*args: str, check: bool = True, timeout: int = 180):
    return _run(["kubectl", *args], check=check, timeout=timeout)


def _apply_files(names: list[str]) -> None:
    for name in names:
        _kubectl("apply", "-f", str(GATE_B / name))


def _apply_admission_secret() -> None:
    manifest = _kubectl(
        "create",
        "secret",
        "generic",
        "gateb-admission",
        f"--from-literal=token={GATE_B_TOKEN}",
        "-n",
        NAMESPACE,
        "--dry-run=client",
        "-o",
        "yaml",
    ).stdout
    _run(["kubectl", "apply", "-f", "-"], input_text=manifest)


def _pod_names() -> set[str]:
    proc = _kubectl(
        "get",
        "pods",
        "-n",
        NAMESPACE,
        "-l",
        "app=gateb-fastapi",
        "-o",
        "jsonpath={.items[*].metadata.name}",
    )
    return set(proc.stdout.split())


def _exec_probe(script: str, *, timeout: int = 60) -> subprocess.CompletedProcess:
    return _kubectl(
        "exec",
        "-n",
        NAMESPACE,
        "gateb-probe",
        "--",
        "python",
        "-c",
        script,
        check=False,
        timeout=timeout,
    )


def _http_script(url: str, timeout: float = 3.0) -> str:
    return f"""
import urllib.request
url = {json.dumps(url)}
try:
    with urllib.request.urlopen(url, timeout={timeout}) as response:
        body = response.read(4000).decode("utf-8", "replace")
        print("STATUS", response.status)
        print(body)
except Exception as exc:
    print("ERROR", type(exc).__name__)
    raise SystemExit(1)
"""


def _http(url: str, timeout: float = 3.0) -> subprocess.CompletedProcess:
    return _exec_probe(_http_script(url, timeout))


def _burst_script(url: str, requests: int = 60) -> str:
    return f"""
import concurrent.futures
import json
import urllib.error
import urllib.request

url = {json.dumps(url)}

def call(_):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return [response.status, None]
    except urllib.error.HTTPError as exc:
        return [exc.code, exc.headers.get("Retry-After")]
    except Exception:
        return [0, None]

with concurrent.futures.ThreadPoolExecutor(max_workers=25) as pool:
    results = list(pool.map(call, range({requests})))
codes = [result[0] for result in results]
retry_after = sorted({{result[1] for result in results if result[1]}})
payload = {{
    "codes": codes,
    "shed": sum(1 for code in codes if code == 429),
    "retry_after": retry_after,
}}
print(json.dumps(payload))
"""


def _controller_events() -> list[dict]:
    proc = _kubectl(
        "logs", "deployment/gateb-controller", "-n", NAMESPACE, check=False
    )
    events = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _deployment_replicas() -> int:
    proc = _kubectl(
        "get",
        "deployment",
        "gateb-fastapi",
        "-n",
        NAMESPACE,
        "-o",
        "jsonpath={.spec.replicas}",
    )
    return int(proc.stdout.strip())


def _route_count(text: str, route: str) -> int:
    match = re.search(rf'route="{re.escape(route)}"\}} (\d+)', text)
    return int(match.group(1)) if match else 0


def _wait_for_scale(timeout_seconds: float = 180.0) -> int:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        replicas = _deployment_replicas()
        if replicas >= 2:
            return replicas
        time.sleep(2.0)
    raise AssertionError("controller did not scale gateb-fastapi to >=2 replicas")


def _wait_for_controller_event(
    name: str, timeout_seconds: float = 180.0
) -> list[dict]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        events = _controller_events()
        if any(event.get("event") == name for event in events):
            return events
        time.sleep(2.0)
    raise AssertionError(f"controller did not emit {name!r} within {timeout_seconds}s")


def _set_admission(
    *,
    active_replicas: int,
    c_max_cpu: float,
    cpu_seconds: float,
    service_time: float,
    boot: bool,
) -> subprocess.CompletedProcess:
    script = f"""
import json
import urllib.request

payload = json.dumps({{
    "active_replicas": {active_replicas},
    "c_max_cpu_cores": {c_max_cpu},
    "cpu_seconds_per_request": {cpu_seconds},
    "service_time_seconds": {service_time},
    "boot_window_active": {boot},
}}).encode("utf-8")
request = urllib.request.Request(
    "http://gateb-fastapi:8000/internal/admission",
    data=payload,
    headers={{
        "content-type": "application/json",
        "x-cloudforge-token": {json.dumps(GATE_B_TOKEN)},
    }},
    method="POST",
)
with urllib.request.urlopen(request, timeout=3) as response:
    print(response.read().decode("utf-8"))
"""
    return _exec_probe(script)


def _write_artifacts(payload: dict[str, object]) -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    for name, value in payload.items():
        path = ARTIFACTS / name
        if isinstance(value, str):
            path.write_text(value, encoding="utf-8")
        else:
            path.write_text(json.dumps(value, indent=2, default=str) + "\n", encoding="utf-8")


def test_gate_b_live_k3d_end_to_end() -> None:
    for tool in ("docker", "kubectl", "k3d"):
        if not _tool(tool):
            pytest.skip(f"{tool} is not available")

    _run(["k3d", "cluster", "delete", CLUSTER], check=False, timeout=180)
    started = datetime.now(UTC)
    initial_pods: set[str] = set()
    probe_results: dict[str, object] = {}
    try:
        _run(["k3d", "cluster", "create", CLUSTER, "--agents", "1", "--wait"], timeout=600)
        _run(
            [
                "docker", "build",
                "-f", "benchmarks/gate_b/Dockerfile.app",
                "-t", "cloudforge/gateb-fastapi:gateb",
                ".",
            ],
            timeout=900,
        )
        _run(
            [
                "docker", "build",
                "-f", "benchmarks/gate_b/Dockerfile.controller",
                "-t", "cloudforge/gateb-controller:gateb",
                ".",
            ],
            timeout=900,
        )
        _run(
            [
                "k3d", "image", "import",
                "cloudforge/gateb-fastapi:gateb",
                "cloudforge/gateb-controller:gateb",
                "-c", CLUSTER,
            ],
            timeout=600,
        )

        _apply_files(
            [
                "00-namespace.yaml",
                "01-rbac.yaml",
                "02-calibration.yaml",
            ]
        )
        _apply_admission_secret()
        _apply_files(
            [
                "03-app.yaml",
                "04-controller.yaml",
                "05-networkpolicy.yaml",
                "06-probe.yaml",
            ]
        )
        _kubectl(
            "rollout", "status", "deployment/gateb-fastapi", "-n", NAMESPACE,
            "--timeout=180s",
        )
        _kubectl(
            "rollout", "status", "deployment/gateb-controller", "-n", NAMESPACE,
            "--timeout=180s",
        )
        _kubectl(
            "wait", "--for=condition=Ready", "pod/gateb-probe", "-n", NAMESPACE,
            "--timeout=120s",
        )
        initial_pods = _pod_names()

        metrics_before = _http("http://gateb-fastapi:8000/metrics")
        assert metrics_before.returncode == 0, metrics_before.stderr
        assert "cloudforge_route_requests_total" in metrics_before.stdout
        assert "cloudforge_pod_cpu_quota_cores" in metrics_before.stdout

        _apply_files(["07-load.yaml"])
        replicas_after = _wait_for_scale()
        events = _wait_for_controller_event("scale_up")
        events = _wait_for_controller_event("boot_ewma")
        scale_events = [event for event in events if event.get("event") == "scale_up"]
        fanouts = [
            event
            for event in events
            if event.get("event") == "admission_fanout" and event.get("boot") is True
        ]
        assert scale_events, f"no scale_up event; events={events[-10:]}"
        assert fanouts, "controller did not fan out a boot-window admission update"

        metrics_after = _http("http://gateb-fastapi:8000/metrics")
        assert metrics_after.returncode == 0
        assert "cloudforge_route_requests_total" in metrics_after.stdout

        app_pods = json.loads(
            _kubectl(
                "get", "pods", "-n", NAMESPACE, "-l", "app=gateb-fastapi", "-o", "json"
            ).stdout
        )["items"]
        per_pod_metrics: dict[str, dict[str, object]] = {}
        for pod in app_pods:
            ip = pod["status"]["podIP"]
            response = _exec_probe(_http_script(f"http://{ip}:8000/metrics"))
            per_pod_metrics[pod["metadata"]["name"]] = {
                "ok": response.returncode == 0,
                "pbkdf2_count": _route_count(response.stdout, "/pbkdf2"),
                "text": response.stdout,
            }
        assert any(
            int(metrics["pbkdf2_count"]) > 0
            for metrics in per_pod_metrics.values()
        ), per_pod_metrics

        burst = _exec_probe(_burst_script("http://gateb-fastapi:8000/pbkdf2", 60), timeout=120)
        burst_payload = json.loads(burst.stdout.strip().splitlines()[-1])
        if burst_payload["shed"] == 0:
            admission = _set_admission(
                active_replicas=1,
                c_max_cpu=0.2,
                cpu_seconds=0.05,
                service_time=0.05,
                boot=True,
            )
            assert admission.returncode == 0, admission.stderr
            burst = _exec_probe(
                _burst_script("http://gateb-fastapi:8000/pbkdf2", 80), timeout=120
            )
            burst_payload = json.loads(burst.stdout.strip().splitlines()[-1])
            _set_admission(
                active_replicas=replicas_after,
                c_max_cpu=1.5,
                cpu_seconds=0.02,
                service_time=0.04,
                boot=False,
            )
        assert burst_payload["shed"] > 0, burst_payload
        assert "5" in burst_payload["retry_after"], burst_payload

        health = _http("http://gateb-fastapi:8000/health")
        metrics = _http("http://gateb-fastapi:8000/metrics")
        metadata = _http("http://169.254.169.254/latest/meta-data/", timeout=3.0)
        public = _http("https://example.com", timeout=3.0)
        ipv6 = _http("http://[fe80::1]", timeout=2.0)
        probe_results = {
            "health": {"ok": health.returncode == 0, "output": health.stdout},
            "metrics": {
                "ok": metrics.returncode == 0,
                "contains_counter": (
                    "cloudforge_route_requests_total" in metrics.stdout
                ),
            },
            "metadata": {"denied": metadata.returncode != 0, "output": metadata.stdout},
            "public": {"denied": public.returncode != 0, "output": public.stdout},
            "ipv6_link_local": {"denied": ipv6.returncode != 0, "output": ipv6.stdout},
        }
        assert probe_results["health"]["ok"]
        assert probe_results["metrics"]["ok"]
        assert probe_results["metadata"]["denied"]
        assert probe_results["public"]["denied"]
        assert probe_results["ipv6_link_local"]["denied"]

        boot_events = [event for event in events if event.get("event") == "boot_ewma"]
        assert boot_events, "controller did not record boot EWMA"
        boot = boot_events[-1]
        assert float(boot["observed_seconds"]) > 0.0
        assert float(boot["before"]) != float(boot["after"])

        # Let the next control ticks capture a loaded capacity-EWMA update.
        time.sleep(12)
        events = _controller_events()
        boot = [event for event in events if event.get("event") == "boot_ewma"][-1]

        pods_json = json.loads(
            _kubectl(
                "get", "pods", "-n", NAMESPACE, "-l", "app=gateb-fastapi", "-o", "json"
            ).stdout
        )
        new_pods = [
            pod
            for pod in pods_json["items"]
            if pod["metadata"]["name"] not in initial_pods
        ]
        assert new_pods, "no new app pod found after scale-up"
        selected = sorted(
            new_pods, key=lambda pod: pod["metadata"]["creationTimestamp"]
        )[0]
        ready_cond = next(
            condition
            for condition in selected["status"]["conditions"]
            if condition["type"] == "Ready"
        )
        created = datetime.fromisoformat(
            selected["metadata"]["creationTimestamp"].replace("Z", "+00:00")
        )
        ready = datetime.fromisoformat(
            ready_cond["lastTransitionTime"].replace("Z", "+00:00")
        )
        independent_boot = max(0.0, (ready - created).total_seconds())
        assert independent_boot > 0.0

        netpol = _kubectl(
            "get", "networkpolicy", "-n", NAMESPACE, "-o", "json"
        ).stdout
        _write_artifacts(
            {
                "run.json": {
                    "cluster": CLUSTER,
                    "namespace": NAMESPACE,
                    "started_at": started.isoformat(),
                    "commit": _run(["git", "rev-parse", "HEAD"]).stdout.strip(),
                    "branch": _run(
                        ["git", "rev-parse", "--abbrev-ref", "HEAD"]
                    ).stdout.strip(),
                    "git_dirty": bool(
                        _run(["git", "status", "--porcelain"]).stdout.strip()
                    ),
                    "docker_ncpu": _run(["docker", "info", "--format", "{{.NCPU}}"]).stdout.strip(),
                    "k3d_version": _run(["k3d", "version"]).stdout.strip(),
                    "images": [
                        "cloudforge/gateb-fastapi:gateb",
                        "cloudforge/gateb-controller:gateb",
                    ],
                },
                "metrics_before.txt": metrics_before.stdout,
                "metrics_after.txt": metrics_after.stdout,
                "per_pod_metrics.json": per_pod_metrics,
                "controller_decisions.jsonl": "\n".join(
                    json.dumps(event, default=str) for event in events
                ),
                "scale_event.json": {
                    "replicas_after": replicas_after,
                    "scale_events": scale_events,
                    "initial_pods": sorted(initial_pods),
                    "new_pods": [pod["metadata"]["name"] for pod in new_pods],
                },
                "boot_measurement.json": {
                    "controller": boot,
                    "independent_seconds": independent_boot,
                    "created_at": created.isoformat(),
                    "ready_at": ready.isoformat(),
                },
                "probe_results.json": {
                    **probe_results,
                    "burst": burst_payload,
                },
                "networkpolicy.json": netpol,
            }
        )
    finally:
        _run(["k3d", "cluster", "delete", CLUSTER], check=False, timeout=300)
