"""Pre-build directive/context hard-block tests (no Docker dispatch)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from cloudforge.sandbox.builder import BuildPolicyError, RootlessBuildkitBuilder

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
