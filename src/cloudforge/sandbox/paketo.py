"""Ephemeral rootless Paketo Buildpacks sandbox.

The Paketo lifecycle runs inside a per-build Docker-in-Docker container with
per-build quotas. The Docker graph directory lives on an ephemeral named volume
(not RAM-backed tmpfs) so the ~1.5 GB Paketo builder does not OOM the container.
The built image is exported with ``docker save`` and imported with ``docker load``
under a size cap.
"""

from __future__ import annotations

import os
import subprocess
import tarfile
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from cloudforge.sandbox.docker_cli import (
    docker_env,
    run_guarded_docker_command,
    validate_local_docker_context,
)

_INNER_DOCKER = "DOCKER_HOST=unix:///run/user/1000/docker.sock"


@dataclass(frozen=True)
class PaketoBuildLimits:
    cpus: float = 2.0
    memory: str = "4g"
    pids: int = 1024
    tmp_size: str = "256m"
    run_size: str = "64m"
    timeout_seconds: int = 1800
    max_image_bytes: int = 2_000_000_000


@dataclass(frozen=True)
class PaketoBuildResult:
    image_tag: str
    image_digest: str
    duration_seconds: float
    builder_name: str
    builder_image: str
    pack_version: str


class RootlessPaketoBuilder:
    """One ephemeral rootless DinD + pack build per repository."""

    def __init__(
        self,
        *,
        image: str | None = None,
        builder: str | None = None,
        network: str | None = None,
        mode: str | None = None,
        pack_version: str | None = None,
    ) -> None:
        self.image = image or os.getenv(
            "CLOUDFORGE_PAKETO_IMAGE", "cloudforge-paketo:local"
        )
        self.builder = builder or os.getenv(
            "CLOUDFORGE_PAKETO_BUILDER",
            "paketobuildpacks/builder-jammy-base:latest"
            "@sha256:7c071a4c9acea364c3f2867e2c7c5941a90f21242a96b63a786ebb3bb1e43eea",
        )
        self.mode = mode or os.getenv("CLOUDFORGE_BUILD_MODE", "host")
        default_network = "cloudforge-build" if self.mode == "compose" else "bridge"
        self.network = network or os.getenv("CLOUDFORGE_BUILD_NETWORK", default_network)
        self.pack_version = pack_version or os.getenv(
            "CLOUDFORGE_PAKETO_PACK_VERSION", "v0.40.11"
        )

    def _container_command(
        self, name: str, state_volume: str, limits: PaketoBuildLimits
    ) -> list[str]:
        return [
            "run",
            "-d",
            "--name",
            name,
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
            # slirp4netns and the inner overlay snapshotter need these devices.
            "--device",
            "/dev/net/tun",
            "--device",
            "/dev/fuse",
            f"--tmpfs=/run:rw,size={limits.run_size},uid=1000,gid=1000",
            "--tmpfs=/run/user/1000:rw,size=64m,uid=1000,gid=1000",
            f"--tmpfs=/tmp:rw,size={limits.tmp_size},mode=1777",
            # The entrypoint generates TLS certs under /certs by default.
            "--tmpfs=/certs:rw,size=1m,uid=1000,gid=1000",
            # The build context and exported image are streamed through here.
            "--tmpfs=/workspace:rw,size=256m,uid=1000,gid=1000",
            "-v",
            f"{state_volume}:/home/rootless/.local/share/docker",
            f"--cpus={limits.cpus}",
            f"--memory={limits.memory}",
            f"--pids-limit={limits.pids}",
            self.image,
        ]

    def _wait_ready(self, name: str, timeout_seconds: float = 30.0) -> None:
        deadline = time.monotonic() + timeout_seconds
        last_error = ""
        while time.monotonic() < deadline:
            proc = run_guarded_docker_command(
                ["exec", name, "sh", "-c", f"{_INNER_DOCKER} docker info"],
                timeout_seconds=30,
                check=False,
            )
            if proc.returncode == 0:
                return
            last_error = (proc.stderr or proc.stdout).strip()
            time.sleep(0.5)
        raise RuntimeError(f"rootless Paketo DinD did not become ready: {last_error}")

    def _startup_diagnostics(self, name: str) -> str:
        try:
            proc = run_guarded_docker_command(
                ["logs", name], timeout_seconds=30, check=False
            )
        except Exception as exc:  # pragma: no cover - diagnostics are best effort
            return f"docker logs unavailable: {exc}"
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return output[-4000:] if output else "no container logs"

    def _stream_context(
        self, name: str, context_dir: Path, timeout_seconds: int = 300
    ) -> None:
        env = docker_env()
        validate_local_docker_context(env)
        with tempfile.TemporaryFile() as err_file:
            proc = subprocess.Popen(
                [
                    "docker",
                    "exec",
                    "-i",
                    name,
                    "tar",
                    "-xf",
                    "-",
                    "-C",
                    "/workspace",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=err_file,
                env=env,
            )
            if proc.stdin is None:  # pragma: no cover - Popen contract
                raise RuntimeError("failed to open Paketo context stdin")
            try:
                with tarfile.open(fileobj=proc.stdin, mode="w|") as archive:
                    for path in sorted(context_dir.rglob("*")):
                        archive.add(path, arcname=path.relative_to(context_dir))
            except BaseException:
                proc.kill()
                proc.wait()
                raise
            finally:
                try:
                    proc.stdin.close()
                except (BrokenPipeError, OSError):
                    pass
            try:
                returncode = proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                proc.wait()
                raise RuntimeError(
                    "timed out streaming build context into Paketo DinD"
                ) from exc
            err_file.seek(0)
            stderr = err_file.read().decode(errors="replace").strip()
        if returncode != 0:
            raise RuntimeError(
                "failed to stream build context into Paketo DinD: " + stderr
            )

    def _export_image(
        self,
        name: str,
        image_tag: str,
        tar_path: Path,
        limits: PaketoBuildLimits,
    ) -> None:
        env = docker_env()
        validate_local_docker_context(env)
        command = [
            "docker",
            "exec",
            name,
            "sh",
            "-c",
            f"{_INNER_DOCKER} docker save {image_tag}",
        ]
        with tempfile.TemporaryFile() as err_file:
            proc = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=err_file, env=env
            )
            if proc.stdout is None:  # pragma: no cover - Popen contract
                raise RuntimeError("failed to open Paketo image stdout")
            total = 0
            try:
                with tar_path.open("wb") as output:
                    while True:
                        chunk = proc.stdout.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > limits.max_image_bytes:
                            proc.kill()
                            proc.wait()
                            raise RuntimeError(
                                "Paketo image exceeds max_image_bytes "
                                f"({total} > {limits.max_image_bytes})"
                            )
                        output.write(chunk)
            except BaseException:
                proc.kill()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass
                tar_path.unlink(missing_ok=True)
                raise
            try:
                returncode = proc.wait(timeout=300)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                proc.wait()
                tar_path.unlink(missing_ok=True)
                raise RuntimeError("timed out exporting Paketo image") from exc
            err_file.seek(0)
            stderr = err_file.read().decode(errors="replace").strip()
        if returncode != 0:
            tar_path.unlink(missing_ok=True)
            raise RuntimeError("Paketo image export failed: " + stderr)
        if total == 0:
            tar_path.unlink(missing_ok=True)
            raise RuntimeError("Paketo produced no image tar")

    def build(
        self,
        *,
        context_dir: Path,
        image_tag: str,
        output_dir: Path,
        limits: PaketoBuildLimits | None = None,
    ) -> PaketoBuildResult:
        limits = limits or PaketoBuildLimits()
        context_dir = Path(context_dir).resolve()
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex[:8]
        name = f"cf-paketo-{token}"
        state_volume = f"cf-paketo-state-{token}"
        tar_path = output_dir / f"{name}.tar"
        started = time.monotonic()
        validate_local_docker_context()

        try:
            try:
                run_guarded_docker_command(
                    self._container_command(name, state_volume, limits),
                    timeout_seconds=120,
                )
                self._wait_ready(name)
            except Exception as exc:
                logs = self._startup_diagnostics(name)
                raise RuntimeError(
                    f"rootless Paketo DinD failed to start: {exc}\n"
                    f"--- docker logs ---\n{logs}"
                ) from exc
            self._stream_context(name, context_dir)
            pack_command = (
                "PACK_HOME=/tmp/.pack XDG_CONFIG_HOME=/tmp/.config "
                f"{_INNER_DOCKER} pack build {image_tag} "
                f"--builder {self.builder} --path /workspace "
                "--trust-builder --docker-host inherit"
            )
            pack_proc = run_guarded_docker_command(
                ["exec", name, "sh", "-c", pack_command],
                timeout_seconds=limits.timeout_seconds,
                check=False,
            )
            if pack_proc.returncode != 0:
                output = (pack_proc.stdout + "\n" + pack_proc.stderr).strip()
                raise RuntimeError("Paketo pack build failed: " + output[-4000:])
            self._export_image(name, image_tag, tar_path, limits)
            run_guarded_docker_command(["load", "-i", str(tar_path)], timeout_seconds=300)
            digest = run_guarded_docker_command(
                ["image", "inspect", "--format", "{{.Id}}", image_tag],
                timeout_seconds=60,
            ).stdout.strip()
            return PaketoBuildResult(
                image_tag=image_tag,
                image_digest=digest,
                duration_seconds=round(time.monotonic() - started, 3),
                builder_name=name,
                builder_image=self.builder,
                pack_version=self.pack_version,
            )
        finally:
            self._cleanup(name, state_volume, tar_path)

    @staticmethod
    def _cleanup(name: str, state_volume: str, tar_path: Path) -> None:
        try:
            run_guarded_docker_command(["rm", "-f", name], timeout_seconds=60)
        except Exception:
            pass
        try:
            run_guarded_docker_command(
                ["volume", "rm", "-f", state_volume], timeout_seconds=60
            )
        except Exception:
            pass
        try:
            tar_path.unlink(missing_ok=True)
        except OSError:
            pass


__all__ = ["PaketoBuildLimits", "PaketoBuildResult", "RootlessPaketoBuilder"]
