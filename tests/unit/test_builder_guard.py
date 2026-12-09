"""Pre-build directive/context hard-block tests (no Docker dispatch)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from cloudforge.sandbox.builder import (
    BuildLimits,
    BuildPolicyError,
    RootlessBuildkitBuilder,
)
from cloudforge.sandbox.docker_cli import docker_env, validate_local_docker_context

_DOCKERIGNORE = ".env\n.env.*\n.envrc\n.git\n"
_VALID = 'FROM alpine:3.20\nCMD ["true"]\n'


@pytest.fixture(autouse=True)
def _forbid_dispatch(monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("pre-build guard dispatched Docker/buildctl")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(
        "cloudforge.sandbox.builder.run_guarded_docker_command", forbidden
    )


def _context(tmp_path: Path, dockerfile: str, *, ignore: bool = True) -> Path:
    (tmp_path / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    if ignore:
        (tmp_path / ".dockerignore").write_text(_DOCKERIGNORE, encoding="utf-8")
    return tmp_path


def _preflight(tmp_path: Path, dockerfile: str, *, ignore: bool = True) -> None:
    context = _context(tmp_path, dockerfile, ignore=ignore)
    RootlessBuildkitBuilder(mode="host").preflight(dockerfile, context)


def test_syntax_directive_is_rejected_before_build(tmp_path: Path) -> None:
    with pytest.raises(BuildPolicyError) as excinfo:
        _preflight(tmp_path, "# syntax=docker/dockerfile:1.7\n" + _VALID)
    assert any("# syntax=" in reason for reason in excinfo.value.reasons)


def test_remote_add_is_rejected_before_build(tmp_path: Path) -> None:
    dockerfile = 'FROM alpine:3.20\nADD https://example.test/x /x\nCMD ["true"]\n'
    with pytest.raises(BuildPolicyError) as excinfo:
        _preflight(tmp_path, dockerfile)
    assert any("ADD" in reason for reason in excinfo.value.reasons)


def test_secret_like_env_is_rejected_before_build(tmp_path: Path) -> None:
    dockerfile = 'FROM alpine:3.20\nENV API_KEY=super-secret\nCMD ["true"]\n'
    with pytest.raises(BuildPolicyError) as excinfo:
        _preflight(tmp_path, dockerfile)
    assert any("secret" in reason.lower() for reason in excinfo.value.reasons)


def test_missing_dockerignore_is_rejected_before_build(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="missing .dockerignore"):
        _preflight(tmp_path, _VALID, ignore=False)


def test_incomplete_dockerignore_is_rejected_before_build(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text(_VALID, encoding="utf-8")
    (tmp_path / ".dockerignore").write_text(".env\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing coverage"):
        RootlessBuildkitBuilder(mode="host").preflight(_VALID, tmp_path)


def test_valid_context_passes_preflight(tmp_path: Path) -> None:
    _preflight(tmp_path, _VALID)


def test_docker_env_rejects_unapproved_host_override(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://evil.example:2375")
    monkeypatch.delenv("CLOUDFORGE_APPROVED_DOCKER_HOST", raising=False)
    monkeypatch.setenv("CLOUDFORGE_DOCKER_CONFIG", str(tmp_path))
    with pytest.raises(RuntimeError, match="DOCKER_HOST"):
        docker_env()


def test_docker_env_allows_only_the_allowlisted_proxy(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
    monkeypatch.setenv(
        "CLOUDFORGE_APPROVED_DOCKER_HOST", "tcp://docker-socket-proxy:2375"
    )
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("CLOUDFORGE_DOCKER_CONFIG", str(tmp_path))

    env = docker_env()
    assert env["DOCKER_HOST"] == "tcp://docker-socket-proxy:2375"
    assert validate_local_docker_context(env) == "tcp://docker-socket-proxy:2375"


def test_builder_command_grants_rootless_tmpfs_and_does_not_auto_remove() -> None:
    command = RootlessBuildkitBuilder(mode="host")._builder_command(
        "cf-buildkit-test", BuildLimits(state_size="1536m", tmp_size="256m")
    )
    assert "--rm" not in command
    assert "--cap-add=SETUID" in command
    assert "--cap-add=SETGID" in command
    assert "--security-opt=no-new-privileges:true" not in command
    assert "--security-opt=systempaths=unconfined" in command
    tmpfs = [part for part in command if part.startswith("--tmpfs=")]
    state = next(
        part for part in tmpfs if "/home/user/.local/share/buildkit" in part
    )
    local_tmp = next(
        part for part in tmpfs if "/home/user/.local/tmp" in part
    )
    docker_home = next(
        part for part in tmpfs if part.startswith("--tmpfs=/home/user/.docker:")
    )
    run_mount = next(part for part in tmpfs if part.startswith("--tmpfs=/run:"))
    tmp_mount = next(part for part in tmpfs if part.startswith("--tmpfs=/tmp:"))
    assert "uid=1000" in state and "gid=1000" in state
    assert "uid=1000" in local_tmp and "gid=1000" in local_tmp
    assert "uid=1000" in docker_home and "gid=1000" in docker_home
    assert "uid=1000" in run_mount and "gid=1000" in run_mount
    assert "mode=1777" in tmp_mount


def test_buildctl_export_includes_tagged_image_name() -> None:
    command = RootlessBuildkitBuilder(mode="host")._buildctl_command(
        "tcp://127.0.0.1:1",
        Path("ctx"),
        Path("ctx/Dockerfile"),
        Path("out.tar"),
        "repo/app:tag",
    )
    output = command[command.index("--output") + 1]
    assert "name=repo/app:tag" in output
    assert output.startswith("type=docker,")
    assert "dest=" in output


def test_buildctl_export_rejects_unsafe_image_name() -> None:
    with pytest.raises(ValueError, match="invalid image reference"):
        RootlessBuildkitBuilder(mode="host")._buildctl_command(
            "tcp://127.0.0.1:1",
            Path("ctx"),
            Path("ctx/Dockerfile"),
            Path("out.tar"),
            "repo/app:tag,bad",
        )
