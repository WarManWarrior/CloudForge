"""K3s/k3d cluster lifecycle, fail-closed context guard, and PodReady boot timer."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from cloudforge.contracts.models import NodeProfile

# Q-19 / Q-35 Option 1: Calibrate on constrained Node B -> deploy on standard Node A.
NODE_A_STANDARD = NodeProfile(
    name="node-a", vcpu_count=2, memory_mb=2048, throttled_disk=False
)
NODE_B_CONSTRAINED = NodeProfile(
    name="node-b", vcpu_count=1, memory_mb=1024, throttled_disk=True
)


def _k3d_env() -> dict[str, str]:
    env = os.environ.copy()
    user_profile = env.get("USERPROFILE", "")
    if user_profile and "DOCKER_CONFIG" not in env:
        env["DOCKER_CONFIG"] = str(Path(user_profile) / ".docker-cloudforge")
    return env


def validate_local_k3d_context(context_name: str) -> None:
    """Fail closed unless context_name is a local k3d-* context (AGENTS.md safety)."""
    if not context_name.startswith("k3d-"):
        raise ValueError(
            f"Refusing non-local Kubernetes context {context_name!r}; "
            "only local 'k3d-*' contexts are permitted."
        )


def compute_pod_boot_latency_seconds(pod_created: datetime, pod_ready: datetime) -> float:
    """Compute Delta t_boot = t(PodReady) - t(PodCreated) in seconds (Q-10, Q-21)."""
    return max(0.0, (pod_ready - pod_created).total_seconds())


def create_k3d_cluster(cluster_name: str, agents: int = 1) -> str:
    """Create a local k3d cluster and return its kubectl context name."""
    if not cluster_name.startswith("cloudforge-"):
        raise ValueError(
            f"Owned k3d cluster name must start with 'cloudforge-', got {cluster_name!r}"
        )
    env = _k3d_env()
    subprocess.run(
        ["k3d", "cluster", "create", cluster_name, "--agents", str(agents), "--wait"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    context_name = f"k3d-{cluster_name}"
    validate_local_k3d_context(context_name)
    return context_name


def delete_k3d_cluster(cluster_name: str) -> None:
    """Delete a local k3d cluster."""
    env = _k3d_env()
    subprocess.run(
        ["k3d", "cluster", "delete", cluster_name],
        env=env,
        capture_output=True,
        text=True,
    )


def import_image_to_k3d(cluster_name: str, image_tag: str) -> None:
    """Import a local Docker image into a k3d cluster."""
    env = _k3d_env()
    subprocess.run(
        ["k3d", "image", "import", image_tag, "-c", cluster_name],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def ensure_namespace(context_name: str, namespace: str) -> None:
    """Create namespace if absent in a validated k3d context."""
    validate_local_k3d_context(context_name)
    env = _k3d_env()
    proc = subprocess.run(
        [
            "kubectl",
            "--context",
            context_name,
            "create",
            "namespace",
            namespace,
            "--dry-run=client",
            "-o",
            "yaml",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        ["kubectl", "--context", context_name, "apply", "-f", "-"],
        input=proc.stdout,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def apply_yaml_manifests(
    context_name: str,
    manifests: list[str],
    namespace: str | None = None,
) -> None:
    """Apply YAML manifests to a validated local k3d context."""
    validate_local_k3d_context(context_name)
    env = _k3d_env()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for idx, content in enumerate(manifests):
            mf = tmp / f"manifest_{idx}.yaml"
            mf.write_text(content, encoding="utf-8")
            cmd = ["kubectl", "--context", context_name, "apply", "-f", str(mf)]
            if namespace:
                cmd.extend(["-n", namespace])
            subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)


def wait_and_measure_pod_boot_latency(
    context_name: str,
    namespace: str,
    label_selector: str,
    timeout_seconds: int = 90,
) -> float:
    """Wait for a pod to become Ready and return Delta t_boot = t(PodReady) - t(PodCreated)."""
    validate_local_k3d_context(context_name)
    env = _k3d_env()
    wait_proc = subprocess.run(
        [
            "kubectl",
            "--context",
            context_name,
            "wait",
            "--for=condition=Ready",
            "pod",
            "-l",
            label_selector,
            "-n",
            namespace,
            f"--timeout={timeout_seconds}s",
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    if wait_proc.returncode != 0:
        desc = subprocess.run(
            [
                "kubectl",
                "--context",
                context_name,
                "get",
                "pods",
                "-l",
                label_selector,
                "-n",
                namespace,
                "-o",
                "wide",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        describe = subprocess.run(
            [
                "kubectl",
                "--context",
                context_name,
                "describe",
                "pods",
                "-l",
                label_selector,
                "-n",
                namespace,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        raise RuntimeError(
            f"Pod readiness wait failed: {wait_proc.stderr.strip()}\n"
            f"Pods:\n{desc.stdout.strip()}\n"
            f"Pod describe:\n{describe.stdout.strip()}\n"
            f"{describe.stderr.strip()}"
        )
    proc = subprocess.run(
        [
            "kubectl",
            "--context",
            context_name,
            "get",
            "pods",
            "-l",
            label_selector,
            "-n",
            namespace,
            "-o",
            "json",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    items = json.loads(proc.stdout).get("items", [])
    if not items:
        raise RuntimeError(f"No pods found for selector {label_selector!r} in {namespace!r}")
    pod = items[0]
    created_str = pod["metadata"]["creationTimestamp"]
    created_dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
    conditions = pod.get("status", {}).get("conditions", [])
    ready_cond = next((c for c in conditions if c.get("type") == "Ready"), None)
    if ready_cond is None or ready_cond.get("status") != "True":
        raise RuntimeError(f"Pod Ready condition missing or false: {conditions}")
    ready_dt = datetime.fromisoformat(ready_cond["lastTransitionTime"].replace("Z", "+00:00"))
    return compute_pod_boot_latency_seconds(created_dt, ready_dt)
