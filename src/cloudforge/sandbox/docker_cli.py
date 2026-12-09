"""Guarded local Docker CLI helpers shared by sandbox and builder modules."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_APPROVED_HOST_ENV = "CLOUDFORGE_APPROVED_DOCKER_HOST"


def _approved_remote_host(env: dict[str, str]) -> str | None:
    """Allow ``DOCKER_HOST`` only when it matches an explicit allowlist value.

    The production runner has no host Docker socket. It reaches the daemon only
    through the restricted ``docker-socket-proxy`` and must be able to name that
    endpoint. Any other ``DOCKER_HOST`` override still fails closed.
    """

    host = (env.get("DOCKER_HOST") or "").strip()
    if not host:
        return None
    approved = (env.get(_APPROVED_HOST_ENV) or "").strip()
    if not approved or host != approved:
        raise RuntimeError(
            "DOCKER_HOST overrides are not allowed for sandbox execution unless "
            f"they match {_APPROVED_HOST_ENV}"
        )
    return host


def docker_env() -> dict[str, str]:
    env = os.environ.copy()
    _approved_remote_host(env)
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
    """Fail closed unless Docker uses the approved local or proxy endpoint."""

    run_env = env or docker_env()
    approved = _approved_remote_host(run_env)
    if approved is not None:
        return approved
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


def run_guarded_docker_command(
    args: list[str], *, timeout_seconds: int = 120, check: bool = True
) -> subprocess.CompletedProcess[str]:
    env = docker_env()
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
        check=check,
    )


__all__ = ["docker_env", "run_guarded_docker_command", "validate_local_docker_context"]
