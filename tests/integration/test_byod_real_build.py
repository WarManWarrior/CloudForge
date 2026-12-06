"""Opt-in real BYOD build through the Sprint 11B rootless sandbox."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from cloudforge.sandbox.builder import BuildLimits, RootlessBuildkitBuilder
from cloudforge.sandbox.runner import run_guarded_docker_command

pytestmark = [pytest.mark.docker, pytest.mark.integration]

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "11_byod_root_only"


def _require() -> None:
    if os.getenv("CLOUDFORGE_BYOD_REAL") != "1":
        pytest.skip("set CLOUDFORGE_BYOD_REAL=1 to run the BYOD real build")
    if shutil.which("docker") is None or shutil.which("buildctl") is None:
        pytest.skip("docker and buildctl are required")


def test_byod_root_only_builds_in_rootless_buildkit(tmp_path: Path) -> None:
    _require()
    context = tmp_path / "context"
    shutil.copytree(FIXTURE, context)
    image_tag = "cloudforge-byod-real-test"
    builder = RootlessBuildkitBuilder(mode="host", network="bridge")
    try:
        result = builder.build(
            context_dir=context,
            dockerfile=context / "Dockerfile",
            image_tag=image_tag,
            output_dir=tmp_path / "output",
            limits=BuildLimits(timeout_seconds=600),
        )
        assert result.image_digest.startswith("sha256:")
        assert result.image_tag == image_tag
    finally:
        try:
            run_guarded_docker_command(
                ["image", "rm", "-f", image_tag], timeout_seconds=120
            )
        except Exception:
            pass
