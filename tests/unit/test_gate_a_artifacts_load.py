"""Frozen Gate A artifacts must keep loading after the contract expansion."""

from __future__ import annotations

import json
from pathlib import Path

from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FallbackPlan,
    FeatureTrace,
    RouteRecord,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SPRINT1 = REPO_ROOT / "artifacts" / "sprint1"


def test_frozen_gate_a_static_routes_still_validate() -> None:
    payload = json.loads((SPRINT1 / "static_routes.json").read_text(encoding="utf-8"))
    assert len(payload) == 20
    for item in payload:
        record = RouteRecord.model_validate(
            {
                **item,
                "analyzer_version": ANALYZER_VERSION,
                "scorer_version": SCORER_VERSION,
            }
        )
        assert record.adapter_id == "legacy"
        assert record.prior_kind == "ast"
        assert record.adapter_version == "0"
        assert isinstance(record.feature_trace, FeatureTrace)


def test_frozen_gate_a_latest_fallback_still_validates() -> None:
    latest = json.loads((SPRINT1 / "LATEST.json").read_text(encoding="utf-8"))
    active = latest["active"]
    fallback = FallbackPlan.model_validate(active["fallback"])
    assert isinstance(fallback.cpu, bool)
    assert isinstance(fallback.memory, bool)
