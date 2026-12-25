"""Graceful Phase 1 fallback and startup-diagnostic redaction."""

from __future__ import annotations

import shutil
from pathlib import Path

from cloudforge.control_plane import runner as runner_module
from cloudforge.control_plane.runner import RealPipelineOutcome, RunnerRequest, execute_pipeline
from cloudforge.control_plane.settings import Settings
from cloudforge.sandbox.runner import redact_startup_diagnostic

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "repo_corpus"


def test_redacts_database_url_and_tokens() -> None:
    raw = (
        "boom\n"
        + "DATABASE_URL="
        + "postgresql://corpus"
        + ":example@db:5432/corpus\n"
        + "REDIS_URL=redis://"
        + ":secret@redis:6379/0\n"
        + "GITHUB_TOKEN=ghp_"
        + "abcdefghijklmnopqrstuvwxyz0123456789\n"
    )
    redacted = redact_startup_diagnostic(raw)
    assert "postgresql://corpus" not in redacted
    assert "example@db" not in redacted
    assert "redis://" not in redacted
    assert "secret@redis" not in redacted
    assert "ghp_" not in redacted
    assert "[REDACTED]" in redacted


def test_phase1_fallback_emits_no_calibration(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    shutil.copytree(CORPUS / "10_postgres_dependent", workspace)
    settings = Settings(
        env="test",
        workspace_root=tmp_path,
        evidence_root=REPO_ROOT / "artifacts",
        benchmark_root=REPO_ROOT / "benchmarks",
    )
    diagnostic = redact_startup_diagnostic(
        "KeyError: 'DATABASE_URL'\n"
        + "DATABASE_URL="
        + "postgresql://corpus"
        + ":example@db:5432/corpus\n"
    )
    monkeypatch.setattr(
        runner_module,
        "_run_real_pipeline",
        lambda *args, **kwargs: RealPipelineOutcome(
            phase1_fallback=True,
            startup_diagnostic=diagnostic,
        ),
    )
    result = execute_pipeline(
        settings,
        RunnerRequest(
            run_id="fallback-test",
            project_id="fallback-project",
            owner_id="owner",
            repo_path=str(workspace),
            repo_url="builtin://corpus-10",
            framework="fastapi",
            mode="real",
            support_tier="tier1_native",
            manager="requirements",
            port=8000,
            health_path="/health",
        ),
    )
    names = [artifact.name for artifact in result.artifacts]
    assert result.status == "completed"
    assert result.stage == "phase1_fallback"
    assert result.execution_mode == "phase1_fallback"
    assert result.metric_source == "not_measured"
    assert result.support_tier == "phase1_fallback"
    assert result.phase1_fallback is True
    assert "deployment.yaml" not in names
    assert "startup-diagnostic.txt" in names
    assert "phase1-fallback.txt" in names
    assert result.calibration_summary["available"] is False
    assert "postgresql://corpus" not in (result.startup_diagnostic or "")
    assert result.route_intelligence
    assert all(item["w_cpu_cal"] is None for item in result.route_intelligence)
    assert all(item["w_mem_cal"] is None for item in result.route_intelligence)
    assert any(item["w_cpu_static"] > 0 for item in result.route_intelligence)
