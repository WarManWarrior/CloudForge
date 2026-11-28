"""Sandbox network isolation and Q-12 Kubernetes NetworkPolicy synthesis."""

from __future__ import annotations

import subprocess


def ensure_isolated_docker_network(
    network_name: str = "cloudforge-sandbox-isolated",
    env: dict[str, str] | None = None,
) -> bool:
    """Create or verify an internal-only Docker bridge network (no external egress)."""
    inspect = subprocess.run(
        ["docker", "network", "inspect", network_name, "--format", "{{.Internal}}"],
        env=env,
        capture_output=True,
        text=True,
    )
    if inspect.returncode == 0:
        if inspect.stdout.strip().lower() == "true":
            return True
        raise RuntimeError(
            f"Docker network '{network_name}' exists but is NOT --internal "
            f"(Internal={inspect.stdout.strip()!r})"
        )

    subprocess.run(
        ["docker", "network", "create", "--driver", "bridge", "--internal", network_name],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return True


def generate_sandbox_network_policy(namespace: str = "cloudforge-sandbox") -> str:
    """Generate a Q-12 deny-all-egress K3s NetworkPolicy YAML for sandbox pods.

    Denies all egress (including RFC1918, 169.254.169.254/32 cloud metadata,
    and fe80::/10 IPv6 link-local ranges) and restricts ingress to the k6 probe runner.
    """
    return f"""apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: cloudforge-sandbox-deny-egress
  namespace: {namespace}
  annotations:
    cloudforge.io/q12-isolation: "deny-all-egress-including-metadata-169.254.169.254-and-fe80"
spec:
  podSelector:
    matchLabels:
      role: cloudforge-sandbox-workload
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector:
            matchLabels:
              role: cloudforge-k6-runner
  egress: []
"""
