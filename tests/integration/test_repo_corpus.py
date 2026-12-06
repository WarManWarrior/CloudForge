"""Artifact-only 12-repo corpus report (no Docker/Node/Java/Go execution)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from cloudforge.cli.corpus import run_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "manifest.yaml"


def test_corpus_reports_eleven_of_eleven_valid_and_never_executes_fixture_12(
    monkeypatch,
) -> None:
    def _forbidden(*args, **kwargs):
        raise AssertionError("artifact-only corpus must not execute subprocesses")

    monkeypatch.setattr(subprocess, "run", _forbidden)
    summary = run_corpus(MANIFEST)
    assert summary["total"] == 12
    assert summary["valid_repos"] == 11
    assert summary["valid_repos_passing"] == 11
    assert summary["blocked"] == 1
    assert summary["passed_full_or_phase1"] == 10
    assert summary["phase1_fallback"] == 1
    assert summary["requires_builder_or_dockerfile"] == 0
    assert summary["phase1_validation_only"] == 0
    assert summary["inert_blocked"] == 1
    assert summary["fixture_12_executed"] is False
    assert all(result.get("matches_expected") for result in summary["results"])
    fixture_12 = next(
        result for result in summary["results"] if result["id"] == "12_malicious_escape"
    )
    assert fixture_12["outcome"] == "inert_blocked"
    assert fixture_12["executed"] is False
    fixture_11 = next(
        result for result in summary["results"] if result["id"] == "11_byod_root_only"
    )
    assert fixture_11["outcome"] == "full_pass"
    assert fixture_11["relaxed_security_context"] is True
    assert fixture_11["n_max"] == 1
    fixture_09 = next(
        result for result in summary["results"] if result["id"] == "09_nextjs_ssr"
    )
    assert fixture_09["build_strategy"] == "paketo"
    assert "buildpacks-plan.yaml" in fixture_09["artifacts"]
    fixture_04 = next(
        result
        for result in summary["results"]
        if result["id"] == "04_typescript_pnpm_native"
    )
    assert fixture_04["iac_summary"]["data_services"]["redis"] is True
    assert fixture_04["iac_artifacts"]
    fixture_10 = next(
        result for result in summary["results"] if result["id"] == "10_postgres_dependent"
    )
    assert fixture_10["iac_summary"]["data_services"]["postgres"] is True
    assert fixture_10["iac_summary"]["enabled"] is True
    fixture_07 = next(
        result
        for result in summary["results"]
        if result["id"] == "07_spring_boot_no_dockerfile"
    )
    assert fixture_07["iac_summary"]["terraform_file_count"] > 0
    assert fixture_07["iac_summary"]["helm_file_count"] > 0
