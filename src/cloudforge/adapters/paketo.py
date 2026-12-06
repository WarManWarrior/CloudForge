"""Paketo Buildpacks constants and adapter metadata.

The builder is pinned by tag plus digest in :mod:`cloudforge.control_plane.settings`
and ``deploy/aws/.env.example``. The default here keeps artifact generation
deterministic when settings are unavailable.
"""

from __future__ import annotations

from cloudforge.adapters.byod import build_paketo_adapter

PAKETO_BUILDER = (
    "paketobuildpacks/builder-jammy-base:latest"
    "@sha256:7c071a4c9acea364c3f2867e2c7c5941a90f21242a96b63a786ebb3bb1e43eea"
)
PAKETO_BUILDPACKS = ("paketo-buildpacks/nodejs",)
PAKETO_ADAPTER = build_paketo_adapter()

__all__ = ["PAKETO_ADAPTER", "PAKETO_BUILDER", "PAKETO_BUILDPACKS"]
