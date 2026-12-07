"""Pinned Paketo sandbox image and builder metadata."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from cloudforge.adapters.paketo import PAKETO_BUILDER
from cloudforge.sandbox.paketo import PaketoBuildLimits, RootlessPaketoBuilder

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = REPO_ROOT / "deploy" / "aws" / "Dockerfile.paketo"


def test_paketo_builder_is_pinned_by_digest() -> None:
    assert "@sha256:" in PAKETO_BUILDER
    builder = RootlessPaketoBuilder(mode="host")
    assert "@sha256:" in builder.builder
    assert builder.image == "cloudforge-paketo:local"
    assert builder.pack_version.startswith("v")


def test_paketo_dockerfile_pins_base_and_pack() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "docker:dind-rootless@sha256:" in text
    assert "PACK_SHA256=" in text
    assert "sha256sum -c -" in text


def test_paketo_container_command_enables_rootless_bootstrap() -> None:
    command = RootlessPaketoBuilder(mode="host")._container_command(
        "cf-paketo-test", "cf-paketo-state-test", PaketoBuildLimits()
    )
    assert "--rm" not in command
    assert "--cap-add=SETUID" in command
    assert "--cap-add=SETGID" in command
    assert "--security-opt=no-new-privileges:true" not in command
    assert "--security-opt=systempaths=unconfined" in command
    assert "/dev/net/tun" in command
    assert "/dev/fuse" in command

    tmpfs = [part for part in command if part.startswith("--tmpfs=")]
    run = next(part for part in tmpfs if part.startswith("--tmpfs=/run:"))
    run_user = next(
        part for part in tmpfs if part.startswith("--tmpfs=/run/user/1000:")
    )
    tmp = next(part for part in tmpfs if part.startswith("--tmpfs=/tmp:"))
    certs = next(part for part in tmpfs if part.startswith("--tmpfs=/certs:"))
    workspace = next(
        part for part in tmpfs if part.startswith("--tmpfs=/workspace:")
    )
    assert "uid=1000" in run and "gid=1000" in run
    assert "uid=1000" in run_user and "gid=1000" in run_user
    assert "mode=1777" in tmp
    assert "uid=1000" in certs and "gid=1000" in certs
    assert "uid=1000" in workspace and "gid=1000" in workspace


def test_paketo_build_includes_logs_on_startup_failure(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[list[str]] = []

    class _Proc:
        returncode = 0

        def __init__(self, stdout: str = "", stderr: str = "") -> None:
            self.stdout = stdout
            self.stderr = stderr

    def _run(args, **kwargs):
        calls.append(args)
        if args[:1] == ["logs"]:
            return _Proc(stdout="rootlesskit: parent error: newuidmap failed")
        return _Proc()

    def _fail_ready(self, name: str) -> None:
        raise RuntimeError("DinD did not become ready")

    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.run_guarded_docker_command", _run
    )
    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.validate_local_docker_context", lambda: None
    )
    monkeypatch.setattr(RootlessPaketoBuilder, "_wait_ready", _fail_ready)

    builder = RootlessPaketoBuilder(mode="host")
    with pytest.raises(RuntimeError) as excinfo:
        builder.build(
            context_dir=tmp_path,
            image_tag="cloudforge-paketo-test",
            output_dir=tmp_path / "out",
        )
    message = str(excinfo.value)
    assert "rootless Paketo DinD failed to start" in message
    assert "newuidmap failed" in message
    assert any(call[:2] == ["rm", "-f"] for call in calls)
    assert any(call[:3] == ["volume", "rm", "-f"] for call in calls)


def test_paketo_build_streams_context_and_image_without_docker_cp(
    tmp_path: Path, monkeypatch
) -> None:
    guarded: list[list[str]] = []
    popen: list[list[str]] = []

    class _RunProc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _run(args, **kwargs):
        guarded.append(args)
        proc = _RunProc()
        if args[:2] == ["image", "inspect"]:
            proc.stdout = "sha256:deadbeef"
        return proc

    class _FakePopen:
        def __init__(self, command, **kwargs):
            popen.append(command)
            self.returncode = 0
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO(b"fake-image-tar")

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            self.returncode = -9

    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.run_guarded_docker_command", _run
    )
    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.validate_local_docker_context",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        RootlessPaketoBuilder, "_wait_ready", lambda self, name: None
    )
    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.subprocess.Popen", _FakePopen
    )

    context = tmp_path / "context"
    context.mkdir()
    (context / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    result = RootlessPaketoBuilder(mode="host").build(
        context_dir=context,
        image_tag="cloudforge-paketo-test",
        output_dir=tmp_path / "out",
    )

    assert result.image_digest == "sha256:deadbeef"
    assert not any(call[:1] == ["cp"] for call in guarded)
    pack_call = next(
        call
        for call in guarded
        if call[:1] == ["exec"] and "pack build" in " ".join(call)
    )
    pack_text = " ".join(pack_call)
    assert "PACK_HOME=/tmp/.pack" in pack_text
    assert "XDG_CONFIG_HOME=/tmp/.config" in pack_text
    assert "--trust-builder" in pack_text
    assert "--docker-host inherit" in pack_text
    stream = next(
        command for command in popen if command[:3] == ["docker", "exec", "-i"]
    )
    assert stream[4:6] == ["tar", "-xf"]
    assert "/workspace" in stream
    save = next(
        command
        for command in popen
        if command[:2] == ["docker", "exec"]
        and "docker save" in " ".join(command)
    )
    assert "docker save cloudforge-paketo-test" in " ".join(save)


def test_paketo_pack_failure_surfaces_output(
    tmp_path: Path, monkeypatch
) -> None:
    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _run(args, **kwargs):
        proc = _Proc()
        if args[:1] == ["exec"] and "pack build" in " ".join(args):
            proc.returncode = 1
            proc.stdout = "pack stdout tail"
            proc.stderr = "pack stderr tail"
        return proc

    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.run_guarded_docker_command", _run
    )
    monkeypatch.setattr(
        "cloudforge.sandbox.paketo.validate_local_docker_context",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        RootlessPaketoBuilder, "_wait_ready", lambda self, name: None
    )
    monkeypatch.setattr(
        RootlessPaketoBuilder, "_stream_context", lambda self, name, ctx: None
    )
    monkeypatch.setattr(
        RootlessPaketoBuilder, "_export_image", lambda *args, **kwargs: None
    )

    with pytest.raises(RuntimeError) as excinfo:
        RootlessPaketoBuilder(mode="host").build(
            context_dir=tmp_path,
            image_tag="cloudforge-paketo-test",
            output_dir=tmp_path / "out",
        )
    message = str(excinfo.value)
    assert "Paketo pack build failed" in message
    assert "pack stdout tail" in message
    assert "pack stderr tail" in message
