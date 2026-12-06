"""Opt-in real Paketo build through the ephemeral rootless DinD sandbox."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from cloudforge.sandbox.paketo import PaketoBuildLimits, RootlessPaketoBuilder
from cloudforge.sandbox.runner import run_guarded_docker_command

pytestmark = [pytest.mark.docker, pytest.mark.integration]

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "09_nextjs_ssr"


def _require() -> None:
    if os.getenv("CLOUDFORGE_PAKETO_REAL") != "1":
        pytest.skip("set CLOUDFORGE_PAKETO_REAL=1 to run the Paketo real build")
    if shutil.which("docker") is None:
        pytest.skip("docker is required")


def test_nextjs_builds_with_pinned_paketo(tmp_path: Path) -> None:
    _require()
    context = tmp_path / "context"
    shutil.copytree(FIXTURE, context)
    image_tag = "cloudforge-paketo-real-test"
    builder = RootlessPaketoBuilder(
        image=os.getenv("CLOUDFORGE_PAKETO_IMAGE", "docker:dind-rootless"),
        builder=os.getenv(
            "CLOUDFORGE_PAKETO_BUILDER",
            "paketobuildpacks/builder-jammy-base:latest",
        ),
        mode="host",
    )
    try:
        result = builder.build(
            context_dir=context,
            image_tag=image_tag,
            output_dir=tmp_path / "output",
            limits=PaketoBuildLimits(timeout_seconds=1800),
        )
        assert result.image_digest.startswith("sha256:")
        assert result.builder_image
    finally:
        try:
            run_guarded_docker_command(
                ["image", "rm", "-f", image_tag], timeout_seconds=120
            )
        except Exception:
            pass
