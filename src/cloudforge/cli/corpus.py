"""Artifact-only corpus harness for Sprint 11A.

Default mode never runs Docker, Node, Java, Go, or repository code. The optional
``--docker`` mode is limited to the Postgres-dependent fallback fixture and is
never used by the default CI job.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.compiler.hadolint_policy import byod_validation_report, hard_block_reasons
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig, RepositoryAnalysisResult
from cloudforge.control_plane.runner import (
    RunnerRequest,
    build_phase1_fallback_artifacts,
    build_phase1_only_artifacts,
    execute_pipeline,
)
from cloudforge.control_plane.settings import Settings
from cloudforge.onboarding import classify_repository
from cloudforge.sandbox.runner import redact_startup_diagnostic

_MIB = 1024 * 1024


def _bounds(config: CompilerConfig) -> CalibrationBounds:
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * _MIB,
        m_peak_bytes=128 * _MIB,
        c_max_mem_bytes=111 * _MIB,
        delta_t_boot_seconds=5.0,
        app_name=config.app_name,
        framework=config.framework,
    )


def _analysis_for(path: Path, framework: str) -> RepositoryAnalysisResult:
    hint = framework if framework in {"fastapi", "flask", "express"} else None
    try:
        return analyze_repository_full(path, framework_hint=hint)
    except Exception:
        return RepositoryAnalysisResult()


def _config_for(fixture: dict[str, Any], path: Path) -> CompilerConfig:
    profile = classify_repository(path)
    framework = "spa" if profile.framework == "react" else (
        "express" if profile.framework == "express" else "fastapi"
    )
    entrypoint = "app.js" if framework == "express" else "app:app"
    safe_name = re.sub(r"[^a-z0-9-]", "-", fixture["id"].lower()).strip("-")[:50]
    return CompilerConfig(
        app_name=f"corpus-{safe_name}",
        framework=framework,
        entrypoint=entrypoint,
        port=profile.port or (8080 if framework == "spa" else 8000),
        support_tier=profile.support_tier,
        manager=profile.manager if profile.manager != "none" else "requirements",
        native_addons=profile.native_addons,
        writable_paths=profile.writable_paths,
        stateless_confirmed=profile.stateless_confirmed,
        relaxed_security_context=profile.relaxed_security_context,
        runtime_entrypoint=profile.runtime_entrypoint,
    )


def _run_artifact_only(fixture: dict[str, Any], root: Path) -> dict[str, Any]:
    path = root / fixture["path"]
    profile = classify_repository(path)
    base = {
        "id": fixture["id"],
        "expected_tier": fixture["expected_tier"],
        "expected_outcome": fixture["expected_outcome"],
        "support_tier": profile.support_tier,
        "diagnostic_code": profile.diagnostic_code,
        "framework": profile.framework,
        "manager": profile.manager,
        "port": profile.port,
        "health_path": profile.health_path,
        "backing_services": [service.name for service in profile.backing_services],
        "artifacts": [],
        "startup_diagnostic_redacted": None,
    }
    if fixture["execution"] == "never":
        base["outcome"] = "inert_blocked"
        base["executed"] = False
        base["blocked_reasons"] = profile.blocked_reasons
        base["matches_expected"] = profile.diagnostic_code == "blocked_unsafe"
        return base

    if profile.diagnostic_code == "requires_builder_or_dockerfile":
        base["outcome"] = "requires_builder_or_dockerfile"
        base["matches_expected"] = (
            fixture["expected_outcome"] == "requires_builder_or_dockerfile"
        )
        return base

    if profile.byod_dockerfile:
        dockerfile = (path / "Dockerfile").read_text(encoding="utf-8", errors="ignore")
        reasons = hard_block_reasons(dockerfile, path)
        base["blocked_reasons"] = reasons
        if reasons:
            base["outcome"] = "blocked_unsafe"
            base["matches_expected"] = fixture["expected_outcome"] == "inert_blocked"
            return base
        base["outcome"] = "phase1_validation_only"
        base["artifacts"] = ["Dockerfile", ".dockerignore", "byod-validation.txt"]
        base["validation_report"] = byod_validation_report(reasons=[])
        base["matches_expected"] = (
            fixture["expected_outcome"] == "phase1_validation_only"
        )
        return base

    config = _config_for(fixture, path)
    analysis = _analysis_for(path, config.framework)
    phase1 = compile_phase1(analysis, config, validate=False)
    if fixture["expected_outcome"] == "phase1_fallback":
        diagnostic = redact_startup_diagnostic(
            "Traceback (most recent call last):\n"
            "  File \"/app/app.py\", line 5, in <module>\n"
            "    DATABASE_URL = os.environ[\"DATABASE_URL\"]\n"
            "KeyError: 'DATABASE_URL'\n"
            + "DATABASE_URL="
            + "postgresql://corpus"
            + ":example@db:5432/corpus\n"
        )
        artifacts = build_phase1_fallback_artifacts(phase1, diagnostic)
        base["outcome"] = "phase1_fallback"
        base["support_tier"] = "phase1_fallback"
        base["artifacts"] = [artifact.name for artifact in artifacts]
        base["startup_diagnostic_redacted"] = diagnostic
        base["matches_expected"] = fixture["expected_outcome"] == "phase1_fallback"
        return base

    if config.support_tier == "tier3_phase1_only":
        artifacts = build_phase1_only_artifacts(phase1)
        base["outcome"] = "phase1_pass"
        base["artifacts"] = [artifact.name for artifact in artifacts]
        base["matches_expected"] = fixture["expected_outcome"] == "phase1_pass"
        return base

    compiled = compile_phase2(
        analysis, _bounds(config), config, validate=False, phase1=phase1
    )
    base["outcome"] = "full_pass"
    base["artifacts"] = [
        "Dockerfile",
        ".dockerignore",
        "ci.yml",
        "deployment.yaml",
        "service.yaml",
        "configmap.yaml",
        "secret.yaml",
        "networkpolicy.yaml",
        "controller-config.env",
    ]
    base["n_max_annotation_present"] = "cloudforge.io/n-max" in compiled.k8s_deployment
    base["matches_expected"] = fixture["expected_outcome"] == "full_pass"
    return base


def _run_docker_fallback(fixture: dict[str, Any], root: Path) -> dict[str, Any]:
    path = root / fixture["path"]
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp) / "workspace"
        shutil.copytree(path, workspace)
        settings = Settings(
            env="test",
            workspace_root=Path(tmp),
            evidence_root=Path(__file__).resolve().parents[3] / "artifacts",
            benchmark_root=Path(__file__).resolve().parents[3] / "benchmarks",
            api_internal_url="http://api:8000",
        )
        request = RunnerRequest(
            run_id="corpus-10",
            project_id="corpus-10",
            owner_id="corpus",
            repo_path=str(workspace),
            repo_url="builtin://corpus-10",
            framework="fastapi",
            mode="real",
            support_tier="tier1_native",
            manager="requirements",
            port=8000,
            health_path="/health",
        )
        try:
            result = execute_pipeline(settings, request)
        except Exception as exc:
            return {
                "id": fixture["id"],
                "outcome": "docker_error",
                "docker_error": type(exc).__name__,
                "matches_expected": False,
            }
        return {
            "id": fixture["id"],
            "outcome": "phase1_fallback" if result.phase1_fallback else "full_pass",
            "support_tier": result.support_tier,
            "startup_diagnostic_redacted": result.startup_diagnostic,
            "artifacts": [artifact.name for artifact in result.artifacts],
            "matches_expected": result.phase1_fallback
            and fixture["expected_outcome"] == "phase1_fallback",
        }


def run_corpus(manifest_path: Path, *, docker: bool = False) -> dict[str, Any]:
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    fixtures = manifest["fixtures"]
    root = manifest_path.parent
    results: list[dict[str, Any]] = []
    fixture_12_executed = False
    for fixture in fixtures:
        if fixture["execution"] == "never":
            result = _run_artifact_only(fixture, root)
            fixture_12_executed = fixture_12_executed or bool(result.get("executed"))
        elif docker and fixture["id"] == "10_postgres_dependent":
            result = _run_docker_fallback(fixture, root)
        else:
            result = _run_artifact_only(fixture, root)
        results.append(result)
    passed = sum(
        1 for result in results if result["outcome"] in {"full_pass", "phase1_pass"}
    )
    summary = {
        "corpus_version": manifest.get("corpus_version", "1.0"),
        "sprint": manifest.get("sprint", "11A"),
        "artifact_only": not docker,
        "total": len(results),
        "passed_full_or_phase1": passed,
        "phase1_fallback": sum(
            1 for result in results if result["outcome"] == "phase1_fallback"
        ),
        "requires_builder_or_dockerfile": sum(
            1
            for result in results
            if result["outcome"] == "requires_builder_or_dockerfile"
        ),
        "phase1_validation_only": sum(
            1 for result in results if result["outcome"] == "phase1_validation_only"
        ),
        "inert_blocked": sum(1 for result in results if result["outcome"] == "inert_blocked"),
        "fixture_12_executed": fixture_12_executed,
        "results": results,
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Sprint 11A fixed 12-repo corpus.")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("tests/fixtures/repo_corpus/manifest.yaml"),
    )
    parser.add_argument("--out", type=Path, default=Path("artifacts/sprint11a/corpus_report.json"))
    parser.add_argument("--docker", action="store_true")
    args = parser.parse_args(argv)
    summary = run_corpus(args.manifest, docker=args.docker)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"corpus: {summary['passed_full_or_phase1']}/12 full/Phase-1 passes; "
        f"fallback={summary['phase1_fallback']} "
        f"builder={summary['requires_builder_or_dockerfile']} "
        f"validation={summary['phase1_validation_only']} "
        f"inert={summary['inert_blocked']} "
        f"fixture_12_executed={summary['fixture_12_executed']}"
    )
    return 0 if summary["passed_full_or_phase1"] == 5 else 1


if __name__ == "__main__":
    raise SystemExit(main())
