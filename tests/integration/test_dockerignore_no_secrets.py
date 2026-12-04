"""Opt-in Docker proof that generated .dockerignore keeps secrets out of images."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.docker, pytest.mark.node]


def test_dockerignore_excludes_env_and_git_from_image(tmp_path: Path) -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker is not available")

    context = tmp_path / "context"
    context.mkdir()
    (context / ".git").mkdir()
    (context / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (context / ".env").write_text("SECRET=do-not-bake\n", encoding="utf-8")
    (context / "app.txt").write_text("ok\n", encoding="utf-8")
    (context / ".dockerignore").write_text(
        ".git\n.env\n.env.*\n.envrc\n", encoding="utf-8"
    )
    (context / "Dockerfile").write_text(
        "FROM alpine:3.20\n"
        "COPY . /app\n"
        "RUN test ! -e /app/.env && test ! -e /app/.git && test -e /app/app.txt\n",
        encoding="utf-8",
    )
    tag = f"cloudforge-dockerignore-test:{uuid.uuid4().hex[:12]}"
    try:
        build = subprocess.run(
            ["docker", "build", "-t", tag, str(context)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert build.returncode == 0, build.stderr
        run = subprocess.run(
            ["docker", "run", "--rm", tag],
            capture_output=True,
            text=True,
            check=False,
        )
        assert run.returncode == 0, run.stderr
    finally:
        subprocess.run(
            ["docker", "image", "rm", "-f", tag],
            capture_output=True,
            text=True,
            check=False,
        )
