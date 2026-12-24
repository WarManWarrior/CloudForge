"""Ephemeral rootless BuildKit builder for untrusted repository builds.

The builder container is created through the guarded local Docker socket, but the
untrusted Dockerfile is executed only inside the rootless BuildKit container. The
host Docker builder is never used for untrusted builds.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from cloudforge.compiler.emit import ensure_build_context
from cloudforge.compiler.hadolint_policy import hard_block_reasons
from cloudforge.sandbox.docker_cli import (
    docker_env,
    run_guarded_docker_command,
    validate_local_docker_context,
)

_IMAGE_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,254}$")


def _validate_image_ref(value: str) -> str:
    """Reject image references that would break BuildKit output attributes."""
    if not isinstance(value, str) or not _IMAGE_REF_RE.match(value):
        raise ValueError(f"invalid image reference {value!r} for BuildKit export")
    return value


class BuildPolicyError(ValueError):
    """Pre-build policy rejection; no builder or build command was dispatched."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


@dataclass(frozen=True)
class BuildLimits:
    """Per-build quotas. tmpfs sizes stay within the memory cap by default."""

    cpus: float = 2.0
    memory: str = "2g"
    pids: int = 512
    state_size: str = "1536m"
    tmp_size: str = "256m"
    timeout_seconds: int = 900
    max_image_bytes: int = 2_000_000_000


@dataclass(frozen=True)
class BuildResult:
    image_tag: str
    image_digest: str
    duration_seconds: float
    builder_name: str
    buildkit_version: str


class RootlessBuildkitBuilder:
    """One ephemeral rootless BuildKit container per build."""

    def __init__(
        self,
        *,
        image: str | None = None,
        network: str | None = None,
        mode: str | None = None,
        buildkit_port: int = 1234,
    ) -> None:
        self.image = image or os.getenv(
            "CLOUDFORGE_BUILDKIT_IMAGE", "moby/buildkit:v0.24.0-rootless"
        )
        self.mode = mode or os.getenv("CLOUDFORGE_BUILD_MODE", "host")
        default_network = "cloudforge-build" if self.mode == "compose" else "bridge"
        self.network = network or os.getenv("CLOUDFORGE_BUILD_NETWORK", default_network)
        self.buildkit_port = buildkit_port
        self.buildctl = shutil.which("buildctl") or "/usr/local/bin/buildctl"
        self.version = self.image.rsplit(":", 1)[-1].replace("-rootless", "")

    def preflight(self, dockerfile_text: str, context_dir: Path) -> None:
        """Reject the build before any Docker or buildctl command is dispatched."""
        reasons = hard_block_reasons(dockerfile_text, Path(context_dir))
        if reasons:
            raise BuildPolicyError(reasons)
        ensure_build_context(Path(context_dir))

    def _address(self, builder_name: str) -> str:
        if self.mode == "compose":
            return f"tcp://{builder_name}:{self.buildkit_port}"
        port_output = run_guarded_docker_command(
            ["port", builder_name, f"{self.buildkit_port}/tcp"], timeout_seconds=30
        ).stdout.strip()
        if not port_output:
            raise RuntimeError("rootless BuildKit did not publish a loopback port")
        host_port = port_output.rsplit(":", 1)[-1]
        return f"tcp://127.0.0.1:{host_port}"

    def _wait_ready(self, address: str, timeout_seconds: float = 25.0) -> None:
        deadline = time.monotonic() + timeout_seconds
        last_error = ""
        while time.monotonic() < deadline:
            proc = subprocess.run(
                [self.buildctl, "--addr", address, "debug", "workers"],
                env=docker_env(),
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0:
                return
            last_error = (proc.stderr or proc.stdout).strip()
            time.sleep(0.25)
        raise RuntimeError(f"rootless BuildKit did not become ready: {last_error}")

    def _startup_diagnostics(self, builder_name: str) -> str:
        try:
            proc = run_guarded_docker_command(
                ["logs", builder_name], timeout_seconds=30
            )
        except Exception as exc:  # pragma: no cover - diagnostics are best effort
            return f"docker logs unavailable: {exc}"
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return output[-4000:] if output else "no container logs"

    def _builder_command(self, builder_name: str, limits: BuildLimits) -> list[str]:
        command = [
            "run",
            "-d",
            "--name",
            builder_name,
            "--network",
            self.network,
            "--cap-drop=ALL",
            # rootlesskit needs newuidmap/newgidmap to write the nested user
            # namespace map. Those helpers require SETUID/SETGID, and
            # no-new-privileges prevents them from acquiring those caps.
            "--cap-add=SETUID",
            "--cap-add=SETGID",
            "--security-opt=seccomp=unconfined",
            "--security-opt=apparmor=unconfined",
            # Rootless runc needs an unmasked /proc to mount a fresh procfs.
            "--security-opt=systempaths=unconfined",
            "--read-only",
            f"--tmpfs=/tmp:rw,size={limits.tmp_size},mode=1777",
            "--tmpfs=/run:rw,size=64m,uid=1000,gid=1000",
            "--tmpfs=/home/user/.local/tmp:rw,size=64m,uid=1000,gid=1000",
            "--tmpfs=/home/user/.docker:rw,size=16m,uid=1000,gid=1000",
            "--tmpfs=/home/user/.local/share/buildkit:rw,"
            f"size={limits.state_size},uid=1000,gid=1000",
            f"--cpus={limits.cpus}",
            f"--memory={limits.memory}",
            f"--pids-limit={limits.pids}",
        ]
        # Never bind the builder gRPC port to 0.0.0.0. Inside Compose the runner
        # reaches the builder over the dedicated bridge network. From a host
        # process we publish an ephemeral loopback port and discover it with
        # ``docker port``.
        if self.mode == "compose":
            command.extend(["--expose", str(self.buildkit_port)])
        else:
            command.extend(["-p", f"127.0.0.1:0:{self.buildkit_port}"])
        command.extend(
            [
                self.image,
                "--addr",
                f"tcp://0.0.0.0:{self.buildkit_port}",
            ]
        )
        return command

    def _buildctl_command(
        self,
        address: str,
        context_dir: Path,
        dockerfile: Path,
        tar_path: Path,
        image_tag: str,
    ) -> list[str]:
        image_ref = _validate_image_ref(image_tag)
        return [
            self.buildctl,
            "--addr",
            address,
            "build",
            "--frontend",
            "dockerfile.v0",
            "--local",
            f"context={context_dir}",
            "--local",
            f"dockerfile={dockerfile.parent}",
            "--opt",
            f"filename={dockerfile.name}",
            "--output",
            f"type=docker,name={image_ref},dest={tar_path}",
        ]

    def build(
        self,
        *,
        context_dir: Path,
        dockerfile: Path,
        image_tag: str,
        output_dir: Path,
        limits: BuildLimits | None = None,
    ) -> BuildResult:
        limits = limits or BuildLimits()
        context_dir = Path(context_dir).resolve()
        dockerfile = Path(dockerfile).resolve()
        if context_dir not in dockerfile.parents:
            raise ValueError("Dockerfile must reside inside the build context")
        self.preflight(
            dockerfile.read_text(encoding="utf-8-sig", errors="ignore"), context_dir
        )
        image_ref = _validate_image_ref(image_tag)

        env = docker_env()
        validate_local_docker_context(env)
        builder_name = f"cf-buildkit-{uuid.uuid4().hex[:8]}"
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        tar_path = output_dir / f"{builder_name}.tar"
        started = time.monotonic()

        try:
            run_guarded_docker_command(
                self._builder_command(builder_name, limits), timeout_seconds=120
            )
            try:
                address = self._address(builder_name)
                self._wait_ready(address)
            except Exception as exc:
                logs = self._startup_diagnostics(builder_name)
                raise RuntimeError(
                    f"rootless BuildKit failed to start: {exc}\n"
                    f"--- docker logs ---\n{logs}"
                ) from exc
            build_proc = subprocess.run(
                self._buildctl_command(
                    address, context_dir, dockerfile, tar_path, image_ref
                ),
                env=env,
                capture_output=True,
                text=True,
                timeout=limits.timeout_seconds,
            )
            if build_proc.returncode != 0:
                raise RuntimeError(
                    "rootless BuildKit build failed: "
                    + (build_proc.stderr or build_proc.stdout).strip()[-4000:]
                )
            if not tar_path.is_file():
                raise RuntimeError("rootless BuildKit produced no image tar")
            size = tar_path.stat().st_size
            if size > limits.max_image_bytes:
                raise RuntimeError(
                    f"rootless BuildKit image exceeds max_image_bytes "
                    f"({size} > {limits.max_image_bytes})"
                )
            run_guarded_docker_command(
                ["load", "-i", str(tar_path)], timeout_seconds=300
            )
            digest = run_guarded_docker_command(
                ["image", "inspect", "--format", "{{.Id}}", image_ref],
                timeout_seconds=60,
            ).stdout.strip()
            return BuildResult(
                image_tag=image_tag,
                image_digest=digest,
                duration_seconds=round(time.monotonic() - started, 3),
                builder_name=builder_name,
                buildkit_version=self.version,
            )
        finally:
            self._cleanup(builder_name, tar_path)

    @staticmethod
    def _cleanup(builder_name: str, tar_path: Path) -> None:
        try:
            if _container_exists(builder_name):
                run_guarded_docker_command(
                    ["rm", "-f", builder_name], timeout_seconds=60
                )
        except Exception:
            pass
        try:
            tar_path.unlink(missing_ok=True)
        except OSError:
            pass


def _container_exists(name: str) -> bool:
    try:
        proc = run_guarded_docker_command(
            ["ps", "-a", "--filter", f"name={name}", "--format", "{{.Names}}"],
            timeout_seconds=30,
        )
    except Exception:
        return False
    return name in proc.stdout.splitlines()


__all__ = [
    "BuildLimits",
    "BuildPolicyError",
    "BuildResult",
    "RootlessBuildkitBuilder",
]
