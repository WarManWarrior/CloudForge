"""Artifact-only 12-repo corpus report (no Docker/Node/Java/Go execution)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from cloudforge.cli.corpus import run_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "manifest.yaml"


def test_corpus_reports_five_of_twelve_and_never_executes_fixture_12(
    monkeypatch,
) -> None:
    def _forbidden(*args, **kwargs):
        raise AssertionError("artifact-only corpus must not execute subprocesses")

    monkeypatch.setattr(subprocess, "run", _forbidden)
    summary = run_corpus(MANIFEST)
    assert summary["total"] == 12
    assert summary["passed_full_or_phase1"] == 5
    assert summary["phase1_fallback"] == 1
    assert summary["requires_builder_or_dockerfile"] == 4
    assert summary["phase1_validation_only"] == 1
    assert summary["inert_blocked"] == 1
    assert summary["fixture_12_executed"] is False
    assert all(result.get("matches_expected") for result in summary["results"])
    fixture_12 = next(
        result for result in summary["results"] if result["id"] == "12_malicious_escape"
    )
    assert fixture_12["outcome"] == "inert_blocked"
    assert fixture_12["executed"] is False
