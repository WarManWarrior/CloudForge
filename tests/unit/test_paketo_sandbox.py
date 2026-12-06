"""Pinned Paketo sandbox image and builder metadata."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.paketo import PAKETO_BUILDER
from cloudforge.sandbox.paketo import RootlessPaketoBuilder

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
