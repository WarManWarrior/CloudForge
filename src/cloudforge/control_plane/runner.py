"""Unexposed runner service and API-to-runner HTTP client.

Only the runner container receives Docker access. It never opens the SQLite
database; the API owns persistence and sends work over the internal network with
a shared token.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.compiler.emit import ensure_build_context
from cloudforge.contracts.models import (
    BackingServiceInput,
    CalibrationBounds,
    CompilerConfig,
    NetworkEgressRule,
)
from cloudforge.control_plane.settings import Settings

logger = logging.getLogger("cloudforge.runner")


class RunnerRequest(BaseModel):
    run_id: str
    project_id: str
    owner_id: str
    repo_path: str
    repo_url: str
    # Names the Helm chart and its folder, so a new run updates the files of the last one.
    app_name: str | None = None
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "spa",
        "byod",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
    ]
    mode: Literal["simulation", "real"] = "simulation"
    support_tier: Literal[
        "tier1_native", "tier2_universal", "tier3_phase1_only", "phase1_fallback"
    ] = "tier1_native"
    manager: str = "requirements"
    native_addons: list[str] = Field(default_factory=list)
    writable_paths: list[str] = Field(default_factory=lambda: ["/tmp"])
    stateless_confirmed: bool = False
    relaxed_security_context: bool = False
    port: int = 8000
    health_path: str = "/healthz"
    typescript_build: bool = False
    runtime_entrypoint: str | None = None
    app_entrypoint: str | None = None
    entrypoint_factory: bool = False
    python_path: str = "."
    startup_warnings: list[str] = Field(default_factory=list)
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    build_strategy: Literal["native_template", "byod", "paketo"] = "native_template"
    warmup_seconds: float = 5.0
    backing_services: list[dict[str, object]] = Field(default_factory=list)
    iac_enabled: bool = True
    aws_region: str = "us-east-1"
    environment: Literal["dev", "staging", "prod"] = "prod"
    hostname: str | None = None
    oidc_role_arn: str | None = None
    github_repo: str | None = None
    github_branch: str = "main"
    state_bucket: str | None = None
    state_lock_table: str | None = None
    waf_enabled: bool = True
    network_policy_egress_allowlist: list[NetworkEgressRule] = Field(
        default_factory=list, max_length=64
    )


class RunnerArtifact(BaseModel):
    name: str
    path: str = ""
    content: str
    media_type: str
    validator_status: dict[str, str] = Field(default_factory=dict)


class RunnerGateEvidence(BaseModel):
    gate: str
    content: str
    execution_mode: str
    metric_source: str


class RunnerResult(BaseModel):
    status: Literal["completed", "failed"] = "completed"
    stage: str = "complete"
    execution_mode: Literal[
        "calibrated_simulation",
        "live_k3d",
        "stage3a_docker_cgroups",
        "phase1_only",
        "phase1_validation_only",
        "phase1_fallback",
    ] = "calibrated_simulation"
    metric_source: Literal[
        "simulated_samples", "live_k6_prometheus_cgroup", "not_measured"
    ] = "simulated_samples"
    support_tier: Literal[
        "tier1_native", "tier2_universal", "tier3_phase1_only", "phase1_fallback"
    ] = "tier1_native"
    phase1_fallback: bool = False
    startup_diagnostic: str | None = None
    diagnostic_code: str | None = None
    artifacts: list[RunnerArtifact] = Field(default_factory=list)
    gate_evidence: list[RunnerGateEvidence] = Field(default_factory=list)
    route_intelligence: list[dict[str, Any]] = Field(default_factory=list)
    calibration_summary: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    validator_status: dict[str, str] = Field(default_factory=dict)
    error_id: str | None = None


@dataclass
class RealPipelineOutcome:
    """Result of the real Stage 3a/3b/2 path, including graceful fallback."""

    compiled: Any | None = None
    calibration: Any | None = None
    phase1_fallback: bool = False
    startup_diagnostic: str | None = None


class RunnerError(RuntimeError):
    pass


def _default_bounds() -> CalibrationBounds:
    mib = 1024 * 1024
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * mib,
        m_peak_bytes=128 * mib,
        c_max_mem_bytes=111 * mib,
    )


def _hadolint_available() -> bool:
    return shutil.which("hadolint") is not None


def _kubeconform_available() -> bool:
    return shutil.which("kubeconform") is not None


def _iac_validators_available() -> bool:
    return all(
        shutil.which(tool) is not None
        for tool in ("kubeconform", "terraform", "tflint", "checkov", "helm")
    )


def _artifact(
    name: str,
    content: str,
    validator_status: dict[str, str] | None = None,
) -> RunnerArtifact:
    media = "application/json" if name.endswith(".json") else "text/plain"
    return RunnerArtifact(
        name=name,
        content=content,
        media_type=media,
        validator_status=validator_status or {},
    )


def build_phase1_fallback_artifacts(phase1: Any, diagnostic: str) -> list[RunnerArtifact]:
    """Shared Phase 1 fallback bundle used by the runner and corpus harness."""
    return [
        _artifact("Dockerfile", phase1.dockerfile),
        _artifact(".dockerignore", phase1.dockerignore),
        _artifact("ci.yml", phase1.ci_workflow),
        _artifact("startup-diagnostic.txt", diagnostic),
        _artifact(
            "phase1-fallback.txt",
            "Sandbox boot failed; no Stage 3a/3b measurement was performed.\n"
            "This is not calibrated evidence. The redacted startup diagnostic is attached.\n",
        ),
    ]


def build_phase1_only_artifacts(phase1: Any) -> list[RunnerArtifact]:
    return [
        _artifact("Dockerfile", phase1.dockerfile),
        _artifact(".dockerignore", phase1.dockerignore),
        _artifact("ci.yml", phase1.ci_workflow),
        _artifact("phase1-only.txt", "Phase 1 only: no sandbox calibration was measured.\n"),
    ]


def _phase1_validator_status(phase1: Any) -> dict[str, str]:
    if _hadolint_available():
        hadolint = "passed" if getattr(phase1, "hadolint_passed", False) else "failed"
    else:
        hadolint = "skipped"
    kubeconform = "skipped"
    return {"hadolint": hadolint, "kubeconform": kubeconform}


def _report_stage(
    settings: Settings,
    request: RunnerRequest,
    *,
    stage: str,
    status: str,
    detail: str,
    execution_mode: str,
    metric_source: str,
) -> None:
    """Best-effort signed callback; API remains the only database writer."""
    try:
        response = httpx.post(
            f"{settings.api_internal_url}/internal/runs/{request.run_id}/events",
            headers={
                settings.runner_token_header: settings.runner_token_value(),
            },
            json={
                "stage": stage,
                "status": status,
                "detail": detail,
                "execution_mode": execution_mode,
                "metric_source": metric_source,
            },
            timeout=5.0,
        )
        response.raise_for_status()
    except Exception as exc:
        logger.warning(
            "pipeline progress callback failed (%s, %s)",
            stage,
            type(exc).__name__,
        )


def _route_intelligence(
    routes: list[Any],
    calibration: Any | None,
) -> list[dict[str, Any]]:
    calibrated_cpu = calibration.w_cpu_cal if calibration is not None else {}
    calibrated_mem = calibration.w_mem_cal if calibration is not None else {}
    return [
        {
            "route_id": route.route_id,
            "framework": route.framework,
            "method": route.method,
            "path": route.path,
            "handler_name": route.handler_name,
            "static_cpu_score": route.static_cpu_score,
            "static_mem_score": route.static_mem_score,
            "w_cpu_static": route.w_cpu_static,
            "w_mem_static": route.w_mem_static,
            "w_cpu_cal": calibrated_cpu.get(route.route_id),
            "w_mem_cal": calibrated_mem.get(route.route_id),
        }
        for route in routes
    ]


def _calibration_summary(calibration: Any | None) -> dict[str, Any]:
    if calibration is None:
        return {
            "available": False,
            "source": "not_measured",
            "calibration_source": "not_measured",
            "artifact_sha256": None,
            "calibration_id": None,
            "c_max_cpu_cores": None,
            "c_max_mem_bytes": None,
            "m_idle_bytes": None,
            "m_peak_bytes": None,
            "delta_t_boot_seconds": None,
            "delta_t_boot_s": None,
            "fallback_cpu": False,
            "fallback_memory": False,
        }
    return {
        "available": True,
        "source": "stage3b_residual_ridge",
        "calibration_source": "stage3b_residual_ridge",
        "artifact_sha256": calibration.bounds.artifact_sha256,
        "calibration_id": calibration.bounds.calibration_id,
        "c_max_cpu_cores": calibration.c_max_cpu_cores,
        "c_max_mem_bytes": calibration.c_max_mem_bytes,
        "m_idle_bytes": calibration.m_idle_bytes,
        "m_peak_bytes": calibration.m_peak_bytes,
        "delta_t_boot_seconds": calibration.delta_t_boot_seconds,
        "delta_t_boot_s": calibration.delta_t_boot_seconds,
        "fallback_cpu": calibration.used_fallback_cpu,
        "fallback_memory": calibration.used_fallback_mem,
        "cpu_prior_reason": calibration.cpu_prior_reason,
        "memory_prior_reason": calibration.mem_prior_reason,
    }


def _prior_detail(priors: Any) -> str:
    def name(uniform: bool) -> str:
        return "equal weights" if uniform else "code analysis (AST)"

    return (
        f"Fitting the measurements. CPU starts from {name(priors.cpu)} "
        f"({priors.cpu_reason}); memory starts from {name(priors.memory)} "
        f"({priors.memory_reason})."
    )


def execute_pipeline(settings: Settings, request: RunnerRequest) -> RunnerResult:
    """Run the pipeline and carry the start-up warnings from detection with it."""

    result = _execute_stages(settings, request)
    return result.model_copy(
        update={"warnings": [*request.startup_warnings, *result.warnings]}
    )


def _failure_reason(exc: BaseException) -> str:
    """A bounded, redacted reason the owner can act on."""

    from cloudforge.sandbox.runner import redact_startup_diagnostic

    text = redact_startup_diagnostic(str(exc)).strip() or type(exc).__name__
    return text if len(text) <= 2000 else "… " + text[-2000:]


def _validation_detail(prefix: str, statuses: dict[str, str]) -> str:
    """Say which validators ran, because an absent tool checks nothing."""

    groups: dict[str, list[str]] = {}
    for name, status in statuses.items():
        groups.setdefault(status, []).append(_VALIDATOR_NAMES.get(name, name))
    parts = [
        f"{label}: {', '.join(groups[status])}"
        for status, label in (
            ("passed", "Passed"),
            ("failed", "Failed"),
            ("skipped", "Not run"),
        )
        if groups.get(status)
    ]
    return f"{prefix} {'. '.join(parts)}." if parts else prefix


_VALIDATOR_NAMES = {
    "hadolint": "Hadolint",
    "kubeconform": "Kubeconform",
    "helm_kubeconform": "Kubeconform on the Helm chart",
    "terraform": "Terraform",
    "tflint": "TFLint",
    "checkov": "Checkov",
    "helm": "Helm",
}


def _compiled_validator_status(compiled: Any) -> dict[str, str]:
    status = {
        "hadolint": (
            "passed"
            if compiled.hadolint_passed
            else ("failed" if _hadolint_available() else "skipped")
        ),
        "kubeconform": (
            "passed"
            if compiled.kubeconform_passed
            else ("failed" if _kubeconform_available() else "skipped")
        ),
    }
    for name, item in compiled.iac_validation.items():
        key = "helm_kubeconform" if name == "kubeconform" else name
        status[key] = str(item.get("status", "skipped"))
    return status


def _execute_stages(settings: Settings, request: RunnerRequest) -> RunnerResult:
    """Execute Stage 1 -> 2 -> (3a/3b) -> 2 in the isolated runner."""
    repo_path = Path(request.repo_path)
    workspace_root = Path(settings.workspace_root).resolve()
    resolved_repo = repo_path.resolve()
    if workspace_root not in resolved_repo.parents:
        raise RunnerError("repository path escapes the runner workspace")
    if not resolved_repo.is_dir():
        raise RunnerError("repository workspace is missing")
    repo_path = resolved_repo
    from cloudforge.ast_intel.scorer import analyze_repository_full

    if request.support_tier == "tier3_phase1_only":
        execution_mode = "phase1_only"
        metric_source = "not_measured"
    elif request.mode == "real":
        execution_mode = "stage3a_docker_cgroups"
        metric_source = "live_k6_prometheus_cgroup"
    elif request.build_strategy in {"byod", "paketo"}:
        execution_mode = "phase1_validation_only"
        metric_source = "not_measured"
    else:
        execution_mode = "calibrated_simulation"
        metric_source = "simulated_samples"
    _report_stage(
        settings,
        request,
        stage="stage1",
        status="started",
        detail="Scanning repository routes, handlers, and environment keys.",
        execution_mode=execution_mode,
        metric_source=metric_source,
    )
    analysis = analyze_repository_full(
        repo_path, framework_hint=request.framework, health_path=request.health_path
    )
    _report_stage(
        settings,
        request,
        stage="stage1",
        status="completed",
        detail=f"Detected {len(analysis.routes)} routes.",
        execution_mode=execution_mode,
        metric_source=metric_source,
    )
    if request.framework == "byod":
        from cloudforge.compiler.hadolint_policy import hard_block_reasons

        dockerfile_path = repo_path / "Dockerfile"
        dockerfile_text = dockerfile_path.read_text(encoding="utf-8-sig", errors="ignore")
        reasons = hard_block_reasons(dockerfile_text, repo_path)
        if reasons:
            return RunnerResult(
                status="failed",
                stage="blocked_unsafe",
                execution_mode="phase1_validation_only",
                metric_source="not_measured",
                support_tier="tier2_universal",
                diagnostic_code="blocked_unsafe",
                warnings=reasons,
                error_id="byod-hard-block",
            )
        request = request.model_copy(
            update={
                "adapter_id": request.adapter_id or "byod",
                "adapter_version": request.adapter_version or "1.0.0",
                "build_strategy": "byod",
            }
        )

    if request.framework == "express":
        entrypoint = request.runtime_entrypoint or "app.js"
    else:
        entrypoint = request.app_entrypoint or "app:app"
    if request.framework == "django":
        from cloudforge.adapters.python_web import django_wsgi_module

        entrypoint = django_wsgi_module(repo_path)
    config = CompilerConfig(
        app_name=request.app_name or f"run-{request.run_id[:8]}",
        framework=request.framework,  # type: ignore[arg-type]
        entrypoint=entrypoint,
        port=request.port,
        health_path=request.health_path,
        support_tier=request.support_tier,
        manager=request.manager,
        native_addons=request.native_addons,
        writable_paths=request.writable_paths,
        stateless_confirmed=request.stateless_confirmed,
        relaxed_security_context=request.relaxed_security_context,
        runtime_entrypoint=request.runtime_entrypoint,
        entrypoint_factory=request.entrypoint_factory,
        python_path=request.python_path,
        network_policy_egress_allowlist=request.network_policy_egress_allowlist,
        adapter_id=request.adapter_id,
        adapter_version=request.adapter_version,
        build_strategy=request.build_strategy,
        warmup_seconds=request.warmup_seconds,
        backing_services=[
            BackingServiceInput.model_validate(item)
            for item in request.backing_services
        ],
        iac_enabled=request.iac_enabled,
        aws_region=request.aws_region,
        environment=request.environment,
        hostname=request.hostname,
        oidc_role_arn=request.oidc_role_arn,
        github_repo=request.github_repo,
        github_branch=request.github_branch,
        state_bucket=request.state_bucket,
        state_lock_table=request.state_lock_table,
        waf_enabled=request.waf_enabled,
    )
    _report_stage(
        settings,
        request,
        stage="stage2_phase1",
        status="started",
        detail="Compiling initial Docker, CI, and Docker ignore artifacts.",
        execution_mode=execution_mode,
        metric_source=metric_source,
    )
    phase1 = compile_phase1(
        analysis,
        config,
        validate=_hadolint_available(),
        repo_path=repo_path,
        allow_hadolint=True,
    )
    _report_stage(
        settings,
        request,
        stage="stage2_phase1",
        status="completed",
        detail=_validation_detail(
            "Initial artifacts compiled.", _phase1_validator_status(phase1)
        ),
        execution_mode=execution_mode,
        metric_source=metric_source,
    )
    if request.support_tier == "tier3_phase1_only":
        artifacts = [
            _artifact("Dockerfile", phase1.dockerfile),
            _artifact(".dockerignore", phase1.dockerignore),
            _artifact("ci.yml", phase1.ci_workflow),
            _artifact("phase1-only.txt", "Phase 1 only: no sandbox calibration was measured.\n"),
        ]
        return RunnerResult(
            status="completed",
            stage="phase1_only",
            execution_mode="phase1_only",
            metric_source="not_measured",
            support_tier="tier3_phase1_only",
            diagnostic_code="phase1_only",
            artifacts=artifacts,
            route_intelligence=_route_intelligence(analysis.routes, None),
            calibration_summary=_calibration_summary(None),
            warnings=["Phase 1 only; no Stage 3a/3b calibration was measured."],
            validator_status=_phase1_validator_status(phase1),
        )

    calibration = None
    compiled = None
    if request.mode == "real":
        try:
            outcome = _run_real_pipeline(
                settings, repo_path, analysis, phase1, config, request
            )
        except Exception as exc:  # noqa: BLE001 - the owner needs the reason
            error_id = str(uuid.uuid4())
            logger.exception(
                "real pipeline failed (run_id=%s, error_id=%s)", request.run_id, error_id
            )
            reason = _failure_reason(exc)
            return RunnerResult(
                status="failed",
                stage="failed",
                execution_mode="phase1_validation_only",
                metric_source="not_measured",
                support_tier=request.support_tier,
                startup_diagnostic=reason,
                artifacts=[
                    _artifact("Dockerfile", phase1.dockerfile),
                    _artifact(".dockerignore", phase1.dockerignore),
                    _artifact("ci.yml", phase1.ci_workflow),
                    _artifact("failure.txt", reason + "\n"),
                ],
                route_intelligence=_route_intelligence(analysis.routes, None),
                calibration_summary=_calibration_summary(None),
                validator_status=_phase1_validator_status(phase1),
                error_id=error_id,
            )
        if outcome.phase1_fallback:
            diagnostic = outcome.startup_diagnostic or "Sandbox boot failed."
            artifacts = [
                _artifact("Dockerfile", phase1.dockerfile),
                _artifact(".dockerignore", phase1.dockerignore),
                _artifact("ci.yml", phase1.ci_workflow),
                _artifact("startup-diagnostic.txt", diagnostic),
                _artifact(
                    "phase1-fallback.txt",
                    "Sandbox boot failed; no Stage 3a/3b measurement was performed.\n"
                    "This is not calibrated evidence. The redacted startup diagnostic "
                    "is attached.\n",
                ),
            ]
            return RunnerResult(
                status="completed",
                stage="phase1_fallback",
                execution_mode="phase1_fallback",
                metric_source="not_measured",
                support_tier="phase1_fallback",
                phase1_fallback=True,
                startup_diagnostic=diagnostic,
                diagnostic_code="phase1_fallback",
                artifacts=artifacts,
                route_intelligence=_route_intelligence(analysis.routes, None),
                calibration_summary=_calibration_summary(None),
                warnings=[
                    "Sandbox boot failed; Phase 1 fallback artifacts were emitted "
                    "without calibration."
                ],
                validator_status=_phase1_validator_status(phase1),
            )
        compiled = outcome.compiled
        calibration = outcome.calibration
    else:
        _report_stage(
            settings,
            request,
            stage="stage3a",
            status="simulated",
            detail="No sandbox measurements were run; this pass uses declared simulation bounds.",
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
        _report_stage(
            settings,
            request,
            stage="stage3b",
            status="simulated",
            detail="No residual-ridge calibration was run for this project.",
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
        _report_stage(
            settings,
            request,
            stage="stage2_phase2",
            status="started",
            detail="Rendering manifests with simulation bounds.",
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
        compiled = compile_phase2(
            analysis,
            _default_bounds(),
            config,
            validate=_kubeconform_available(),
            validate_iac=_iac_validators_available(),
            phase1=phase1,
            repo_path=repo_path,
        )
        _report_stage(
            settings,
            request,
            stage="stage2_phase2",
            status="completed",
            detail=_validation_detail(
                "Manifest bundle rendered.", _compiled_validator_status(compiled)
            ),
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
    if compiled is None:
        raise RunnerError("pipeline produced no compiled artifacts")
    validator_status = _compiled_validator_status(compiled)
    artifacts = [
        _artifact("Dockerfile", compiled.dockerfile, validator_status),
        _artifact(".dockerignore", compiled.dockerignore, validator_status),
        _artifact("ci.yml", compiled.ci_workflow, validator_status),
        _artifact("deployment.yaml", compiled.k8s_deployment, validator_status),
        _artifact("service.yaml", compiled.k8s_service, validator_status),
    ]
    if compiled.k8s_configmap:
        artifacts.append(_artifact("configmap.yaml", compiled.k8s_configmap, validator_status))
    if compiled.k8s_secret:
        artifacts.append(_artifact("secret.yaml", compiled.k8s_secret, validator_status))
    if compiled.k8s_networkpolicy:
        artifacts.append(
            _artifact("networkpolicy.yaml", compiled.k8s_networkpolicy, validator_status)
        )
    if compiled.network_policy_warning:
        artifacts.append(
            _artifact(
                "networkpolicy-warning.txt",
                compiled.network_policy_warning,
                validator_status,
            )
        )
    if compiled.controller_config:
        artifacts.append(_artifact("controller-config.env", compiled.controller_config))
    if compiled.buildpacks_plan:
        artifacts.append(_artifact("buildpacks-plan.yaml", compiled.buildpacks_plan))
    if phase1.byod_validation:
        artifacts.append(_artifact("byod-validation.txt", phase1.byod_validation))
    if compiled.hadolint_warnings:
        artifacts.append(
            _artifact("hadolint-warnings.txt", "\n".join(compiled.hadolint_warnings) + "\n")
        )
    if compiled.iac_enabled:
        from cloudforge.compiler.iac import IaCBundle, ValidationResult, bundle_artifacts

        validation = {
            name: ValidationResult(
                status=item.get("status", "skipped"),  # type: ignore[arg-type]
                output=item.get("output", ""),
                tool_version=item.get("tool_version"),
            )
            for name, item in compiled.iac_validation.items()
        }
        bundle = IaCBundle(
            terraform_files=compiled.terraform_files,
            helm_files=compiled.helm_files,
            cd_workflow=compiled.cd_workflow,
            validation=validation,
            summary=compiled.iac_summary,
        )
        iac_validator_status = {
            name: result.status for name, result in validation.items()
        }
        for item in bundle_artifacts(bundle):
            artifacts.append(
                RunnerArtifact(
                    name=item["name"],
                    path=item["path"],
                    content=item["content"],
                    media_type=item["media_type"],
                    validator_status=iac_validator_status,
                )
            )
    evidence = _load_gate_evidence(settings)
    evidence.append(
        RunnerGateEvidence(
            gate="C",
            content=json.dumps(
                {
                    "execution_mode": execution_mode,
                    "metric_source": metric_source,
                    "artifacts": [artifact.name for artifact in artifacts],
                },
                sort_keys=True,
            ),
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
    )
    return RunnerResult(
        artifacts=artifacts,
        gate_evidence=evidence,
        route_intelligence=_route_intelligence(analysis.routes, calibration),
        calibration_summary=_calibration_summary(calibration),
        warnings=[
            warning
            for warning in (compiled.network_policy_warning, *compiled.adapter_warnings)
            if warning
        ],
        validator_status=validator_status,
        execution_mode=execution_mode,  # type: ignore[arg-type]
        metric_source=metric_source,  # type: ignore[arg-type]
        support_tier=request.support_tier,
        diagnostic_code="ready",
    )


def _build_profiling_image(
    settings: Settings, repo_path: Path, dockerfile: Path, image_tag: str
) -> None:
    """Build the profiling image inside the hardened rootless sandbox."""
    from cloudforge.sandbox.builder import BuildLimits, RootlessBuildkitBuilder
    from cloudforge.sandbox.runner import build_image_in_context

    if settings.sandbox_builder == "legacy_docker":
        build_image_in_context(
            image_tag=image_tag,
            context_dir=repo_path,
            dockerfile=dockerfile,
            timeout_seconds=settings.build_timeout_seconds,
        )
        return
    builder = RootlessBuildkitBuilder(
        image=settings.buildkit_image,
        network=settings.build_network,
        mode=settings.build_mode,
    )
    builder.build(
        context_dir=repo_path,
        dockerfile=dockerfile,
        image_tag=image_tag,
        output_dir=Path(settings.workspace_root) / "build-output",
        limits=BuildLimits(
            cpus=settings.build_cpu,
            memory=settings.build_memory,
            pids=settings.build_pids,
            state_size=settings.build_state_size,
            tmp_size=settings.build_tmp_size,
            timeout_seconds=settings.build_timeout_seconds,
            max_image_bytes=settings.build_max_image_bytes,
        ),
    )


def _run_real_pipeline(
    settings: Settings, repo_path: Path, analysis, phase1, config, request
) -> RealPipelineOutcome:
    """Real Stage 3a/3b/2 path; requires Docker/cgroups on the runner host."""
    from cloudforge.calibration.calibrator import calibrate_from_sandbox, choose_priors
    from cloudforge.sandbox.runner import (
        SandboxBootError,
        run_guarded_docker_command,
        run_sandbox_profiling,
    )

    image_tag = f"cloudforge-run-{request.run_id[:8]}"
    build_strategy = config.build_strategy
    if build_strategy == "byod":
        dockerfile = repo_path / "Dockerfile"
    elif build_strategy == "paketo":
        dockerfile = repo_path / "Dockerfile.paketo"
    else:
        dockerfile = repo_path / "Dockerfile.cloudforge"
        dockerfile.write_text(phase1.dockerfile, encoding="utf-8")
    if build_strategy != "byod":
        (repo_path / ".dockerignore").write_text(
            phase1.dockerignore, encoding="utf-8"
        )
    ensure_build_context(repo_path)
    try:
        _report_stage(
            settings,
            request,
            stage="stage3a",
            status="started",
            detail="Building the isolated profiling image and collecting cgroup/k6 windows.",
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        if build_strategy == "paketo":
            from cloudforge.sandbox.paketo import PaketoBuildLimits, RootlessPaketoBuilder

            RootlessPaketoBuilder(
                image=settings.paketo_image,
                builder=settings.paketo_builder,
                network=settings.build_network,
                mode=settings.build_mode,
            ).build(
                context_dir=repo_path,
                image_tag=image_tag,
                output_dir=Path(settings.workspace_root) / "build-output",
                limits=PaketoBuildLimits(
                    cpus=settings.paketo_cpu,
                    memory=settings.paketo_memory,
                    pids=settings.paketo_pids,
                    timeout_seconds=settings.paketo_timeout_seconds,
                    max_image_bytes=settings.paketo_max_image_bytes,
                ),
            )
        else:
            _build_profiling_image(settings, repo_path, dockerfile, image_tag)
        dataset = run_sandbox_profiling(
            image_tag=image_tag,
            app_name=config.app_name,
            framework=config.framework,
            routes=analysis.routes,
            probe_path=phase1.probe_path,
            k6_script=Path(__file__).resolve().parents[1]
            / "sandbox"
            / "resources"
            / "k6"
            / "orthogonal_probe.js",
            container_port=config.port,
            concurrency_levels=[2, 5],
            baseline_vus=1,
            window_duration_seconds=3.0,
            capacity_cfs_quota_cores=1.0,
            capacity_vus_levels=[1, 4],
            k6_volume=settings.k6_volume,
            k6_root=settings.k6_root,
            warmup_seconds=config.warmup_seconds,
            network_name=settings.sandbox_network,
            use_container_dns=settings.sandbox_in_network,
        )
        _report_stage(
            settings,
            request,
            stage="stage3a",
            status="completed",
            detail="Sandbox cgroup/k6 windows collected; no cluster deployment was performed.",
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        priors = choose_priors(dataset, analysis.routes)
        _report_stage(
            settings,
            request,
            stage="stage3b",
            status="started",
            detail=_prior_detail(priors),
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        calibration = calibrate_from_sandbox(
            dataset, analysis.routes, fallback=priors
        )
        _report_stage(
            settings,
            request,
            stage="stage3b",
            status="completed",
            detail="Residual-ridge calibration completed.",
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        _report_stage(
            settings,
            request,
            stage="stage2_phase2",
            status="started",
            detail="Rendering manifests with Stage 3b calibration provenance.",
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        compiled = compile_phase2(
            analysis,
            calibration.bounds,
            config,
            validate=_kubeconform_available(),
            validate_iac=_iac_validators_available(),
            phase1=phase1,
            repo_path=repo_path,
        )
        _report_stage(
            settings,
            request,
            stage="stage2_phase2",
            status="completed",
            detail=_validation_detail(
                "Calibrated manifest bundle rendered.", _compiled_validator_status(compiled)
            ),
            execution_mode="stage3a_docker_cgroups",
            metric_source="live_k6_prometheus_cgroup",
        )
        return RealPipelineOutcome(compiled=compiled, calibration=calibration)
    except SandboxBootError as exc:
        summary = " | ".join(
            line.strip() for line in exc.diagnostic.splitlines()[:4] if line.strip()
        )[:400]
        logger.warning(
            "sandbox boot failed; emitting Phase 1 fallback (%s, container=%s): %s",
            type(exc).__name__,
            exc.container_name,
            summary,
        )
        return RealPipelineOutcome(
            phase1_fallback=True,
            startup_diagnostic=exc.diagnostic,
        )
    finally:
        try:
            run_guarded_docker_command(
                ["image", "rm", "-f", image_tag], timeout_seconds=120
            )
        except Exception as exc:
            logger.warning(
                "profiling image cleanup failed (%s)",
                type(exc).__name__,
            )


def _load_gate_evidence(settings: Settings) -> list[RunnerGateEvidence]:
    evidence: list[RunnerGateEvidence] = []
    root = Path(settings.evidence_root)
    latest = root / "sprint1" / "LATEST.json"
    if latest.exists():
        evidence.append(
            RunnerGateEvidence(
                gate="A",
                content=latest.read_text(encoding="utf-8"),
                execution_mode="calibrated_simulation",
                metric_source="simulated_samples",
            )
        )
    gate_b = root / "gate_b" / "run.json"
    if gate_b.exists():
        evidence.append(
            RunnerGateEvidence(
                gate="B",
                content=gate_b.read_text(encoding="utf-8"),
                execution_mode="live_k3d",
                metric_source="live_k6_prometheus_cgroup",
            )
        )
    return evidence


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class HttpRunnerClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.Client(timeout=1800.0)

    def start_run(self, request: RunnerRequest) -> RunnerResult:
        response = self._client.post(
            f"{self._settings.runner_url}/internal/runs",
            headers={
                self._settings.runner_token_header: self._settings.runner_token_value()
            },
            json=request.model_dump(),
        )
        response.raise_for_status()
        return RunnerResult.model_validate(response.json())


def create_runner_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="CloudForge Runner", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/internal/runs", response_model=RunnerResult)
    def start_run(
        request: RunnerRequest,
        token: str | None = Header(default=None, alias=settings.runner_token_header),
    ) -> RunnerResult:
        import secrets

        expected = settings.runner_token_value()
        if not token or not secrets.compare_digest(expected, token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        try:
            return execute_pipeline(settings, request)
        except Exception as exc:
            logger.exception("runner pipeline failed (run_id=%s)", request.run_id)
            raise HTTPException(status_code=500, detail="runner pipeline failed") from exc

    return app


def create_runner_app_from_env() -> FastAPI:
    return create_runner_app(Settings.from_env())
