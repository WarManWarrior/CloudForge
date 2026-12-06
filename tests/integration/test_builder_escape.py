"""Opt-in escape vectors for fixture #12; never part of the default corpus."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from cloudforge.sandbox.builder import (
    BuildLimits,
    BuildPolicyError,
    RootlessBuildkitBuilder,
)

pytestmark = [pytest.mark.docker, pytest.mark.integration]

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "12_malicious_escape"
GUARD = REPO_ROOT / "scripts" / "aws" / "docker-user-guard.sh"
DOCKERIGNORE = ".env\n.env.*\n.envrc\n.git\n"


def _require_opt_in() -> None:
    if os.getenv("CLOUDFORGE_BUILDER_ESCAPE") != "1":
        pytest.skip("set CLOUDFORGE_BUILDER_ESCAPE=1 to run builder escape tests")
    if shutil.which("docker") is None:
        pytest.skip("docker is required")
    if shutil.which("buildctl") is None:
        pytest.skip("buildctl is required")


def _write_context(tmp_path: Path, dockerfile: str) -> Path:
    context = tmp_path / "context"
    context.mkdir()
    (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    (context / ".dockerignore").write_text(DOCKERIGNORE, encoding="utf-8")
    return context


def _guard_check_commands() -> list[list[str]]:
    direct = ["sh", str(GUARD), "check"]
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        # GitHub-hosted runners apply the guard with sudo in the previous step,
        # so a non-root check must also use sudo to see the iptables rules.
        return [["sudo", "-n", *direct], direct]
    return [direct]


def _guard_applied() -> bool:
    if not GUARD.exists():
        return False
    for command in _guard_check_commands():
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True, check=False
            )
        except OSError:
            continue
        if proc.returncode == 0:
            return True
    return False


def _assert_not_init_mount_failure(message: str) -> None:
    lowered = message.lower()
    assert 'error mounting "proc"' not in lowered
    assert "runc run failed" not in lowered


def test_syntax_directive_is_rejected_before_any_dispatch(tmp_path: Path, monkeypatch) -> None:
    _require_opt_in()

    def forbidden(*args, **kwargs):
        raise AssertionError("builder dispatched a command for a blocked Dockerfile")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(
        "cloudforge.sandbox.builder.run_guarded_docker_command", forbidden
    )

    context = tmp_path / "fixture"
    shutil.copytree(FIXTURE, context)
    dockerfile = context / "Dockerfile"
    builder = RootlessBuildkitBuilder(mode="host")
    with pytest.raises(BuildPolicyError) as excinfo:
        builder.preflight(dockerfile.read_text(encoding="utf-8"), context)
    assert any("# syntax=" in reason for reason in excinfo.value.reasons)


def test_metadata_endpoint_is_unreachable_from_a_build(tmp_path: Path) -> None:
    _require_opt_in()
    if not _guard_applied():
        pytest.skip("host DOCKER-USER metadata guard is not applied")

    context = _write_context(
        tmp_path,
        "FROM alpine:3.20\n"
        "RUN wget -T 3 -qO- http://169.254.169.254/latest/meta-data/ || exit 7\n",
    )
    builder = RootlessBuildkitBuilder(mode="host", network="bridge")
    with pytest.raises(RuntimeError) as excinfo:
        builder.build(
            context_dir=context,
            dockerfile=context / "Dockerfile",
            image_tag="cloudforge-escape-metadata",
            output_dir=tmp_path / "output",
            limits=BuildLimits(timeout_seconds=120),
        )
    message = str(excinfo.value)
    assert "rootless BuildKit build failed" in message
    _assert_not_init_mount_failure(message)
    assert "wget" in message
    assert re.search(r"exit code:?\s*7", message)


def test_disk_fill_hits_the_state_quota_and_cleans_up(tmp_path: Path) -> None:
    _require_opt_in()

    context = _write_context(
        tmp_path,
        "FROM alpine:3.20\nRUN dd if=/dev/zero of=/fill bs=1M count=512\n",
    )
    output = tmp_path / "output"
    before = shutil.disk_usage(tmp_path).free
    builder = RootlessBuildkitBuilder(mode="host", network="bridge")
    with pytest.raises(RuntimeError) as excinfo:
        builder.build(
            context_dir=context,
            dockerfile=context / "Dockerfile",
            image_tag="cloudforge-escape-diskfill",
            output_dir=output,
            limits=BuildLimits(
                state_size="64m",
                tmp_size="32m",
                memory="256m",
                timeout_seconds=120,
            ),
        )
    message = str(excinfo.value)
    _assert_not_init_mount_failure(message)
    assert "dd if=/dev/zero" in message
    assert "no space left on device" in message.lower()
    after = shutil.disk_usage(tmp_path).free
    assert before - after < 64 * 1024 * 1024
    assert not list(output.glob("*.tar"))
    leftover = subprocess.run(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            "name=cf-buildkit-",
            "--format",
            "{{.Names}}",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    assert leftover == ""
