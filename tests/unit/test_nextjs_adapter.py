"""Next.js filesystem discovery and artifact-only Paketo plan."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.discovery import discover_nextjs_routes
from cloudforge.adapters.registry import build_plan
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1
from cloudforge.contracts.models import CompilerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "09_nextjs_ssr"


def test_nextjs_filesystem_discovery() -> None:
    paths = {path for path, _ in discover_nextjs_routes(FIXTURE)}
    assert "/" in paths
    assert "/api/health" in paths


def test_nextjs_plan_is_paketo_and_never_invokes_pack_in_artifact_mode() -> None:
    config = CompilerConfig(
        app_name="nextjs-test",
        framework="nextjs",
        port=3000,
        health_path="/api/health",
        build_strategy="paketo",
    )
    plan = build_plan(config, FIXTURE)
    assert plan.strategy == "paketo"
    assert "paketo-buildpacks/nodejs" in plan.buildpacks

    analysis = analyze_repository_full(
        FIXTURE, framework_hint="nextjs", health_path="/api/health"
    )
    phase1 = compile_phase1(analysis, config, repo_path=FIXTURE)
    assert phase1.build_strategy == "paketo"
    assert phase1.buildpacks_plan is not None
    assert "builder:" in phase1.buildpacks_plan
    assert "pack build" in phase1.ci_workflow
    assert "FROM node:22-slim" in phase1.dockerfile
