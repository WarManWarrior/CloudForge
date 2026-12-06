"""Two-phase Artifact Compiler (Stage 2, artifact-compiler ownership)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from cloudforge.adapters import adapter_metadata, build_plan
from cloudforge.compiler.hadolint_policy import byod_validation_report, hard_block_reasons
from cloudforge.compiler.iac import render_bundle
from cloudforge.compiler.network_policy import (
    generate_workload_network_policy,
    workload_network_policy_warning,
)
from cloudforge.compiler.sizing import compute_resource_spec
from cloudforge.compiler.validators import validate_dockerfile_hadolint, validate_k8s_kubeconform
from cloudforge.contracts.models import (
    CalibrationBounds,
    CompiledArtifacts,
    CompilerConfig,
    Phase1Artifacts,
    RepositoryAnalysisResult,
    RouteRecord,
)
from cloudforge.sanitize import (
    build_env_entries,
    classify_env_keys,
    image_reference,
    validate_env_keys,
    validate_probe_path,
)

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_PROBE_PRIORITY = ("/healthz", "/health", "/readyz", "/ping", "/actuator/health", "/api/health")
_STARTUP_PROBE_PERIOD_SECONDS = 5


def _jinja_env() -> Environment:  # non-HTML YAML/Dockerfile/CI; scalars use tojson
    return Environment(  # nosec B701
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
    )


def _resource_name(app_name: str, suffix: str) -> str:
    """Build a DNS-1123 label that stays within the 63-character limit."""
    combined = f"{app_name}-{suffix}"
    return combined[:63].rstrip("-")


def select_probe_path(routes: list[RouteRecord]) -> tuple[str, str | None]:
    """Select readiness/liveness probe path per Q-31 Option 1.

    Checks GET routes in priority order (/healthz, /health, /readyz, /ping).
    Falls back to /healthz with a clear PR warning if no health route is found.
    """
    get_paths = {r.path for r in routes if r.method.upper() == "GET"}
    for candidate in _PROBE_PRIORITY:
        if candidate in get_paths:
            return candidate, None

    warning = (
        "No health route (/healthz, /health, /readyz, /ping) detected in repository AST; "
        "defaulting Kubernetes readiness/liveness probes to /healthz. "
        "Ensure the application exposes /healthz or update the probe path before merge."
    )
    return "/healthz", warning


def _n_max_for(config: CompilerConfig) -> int:
    if config.support_tier == "tier2_universal" and not config.stateless_confirmed:
        return 1
    return config.n_max


def _controller_config(config: CompilerConfig, probe_path: str) -> str:
    lines = [
        f"CF_N_MIN={config.replicas if config.replicas > 0 else 1}",
        f"CF_N_MAX={_n_max_for(config)}",
        "CF_THETA_SAFETY=0.75",
        f"CF_POD_PORT={config.port}",
        f"CF_HEALTH_PATH={probe_path}",
        "CF_CALIBRATION_PATH=/etc/cloudforge/calibration.json",
    ]
    if config.support_tier == "tier2_universal":
        lines.append(f"CF_STATELESS_CONFIRMED={str(config.stateless_confirmed).lower()}")
    return "\n".join(lines) + "\n"


def _validate_ci_workflow(ci_workflow: str) -> None:
    try:
        parsed = yaml.safe_load(ci_workflow)
    except yaml.YAMLError as exc:
        raise ValueError(f"Generated CI workflow is not valid YAML: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Generated CI workflow must parse to a YAML mapping")


def compile_phase1(
    analysis: RepositoryAnalysisResult,
    config: CompilerConfig,
    *,
    validate: bool = False,
    repo_path: Path | None = None,
    allow_hadolint: bool = False,
) -> Phase1Artifacts:
    """Phase 1: synthesize hardened Dockerfile and CI workflow from Stage 1 analysis.

    CI YAML is always parsed with ``yaml.safe_load``. External Hadolint
    execution only runs when ``validate=True`` so unit tests and the wheel
    smoke test never depend on host binaries.
    """
    env = _jinja_env()
    plan = build_plan(config, repo_path)
    image_ref = image_reference(config.image_repo, config.image_tag)

    if plan.strategy == "byod":
        dockerfile = plan.dockerfile_text or ""
        dockerignore = ""
        if repo_path is not None:
            ignore_path = Path(repo_path) / ".dockerignore"
            if ignore_path.is_file():
                dockerignore = ignore_path.read_text(encoding="utf-8", errors="ignore")
        if not dockerignore:
            dockerignore = env.get_template("dockerignore.j2").render()
        reasons = hard_block_reasons(
            dockerfile, Path(repo_path) if repo_path is not None else None
        )
        from cloudforge.compiler.hadolint_policy import (
            style_warning_status,
            style_warnings,
        )

        if allow_hadolint:
            byod_style_warnings = style_warnings(dockerfile)
            hadolint_status = style_warning_status(dockerfile)
        else:
            byod_style_warnings = []
            hadolint_status = "skipped"
        byod_validation = byod_validation_report(reasons, warnings=byod_style_warnings)
    else:
        template_name = plan.template_name or "Dockerfile.python.j2"
        dockerfile = env.get_template(template_name).render(
            **plan.context, build_strategy=plan.strategy
        )
        dockerignore = env.get_template("dockerignore.j2").render()
        byod_validation = None
        byod_style_warnings = []
        hadolint_status = "skipped"

    if plan.strategy == "paketo":
        from cloudforge.adapters.paketo import PAKETO_BUILDER, PAKETO_BUILDPACKS

        buildpacks_plan = env.get_template("buildpacks_plan.yaml.j2").render(
            builder=PAKETO_BUILDER,
            buildpacks=PAKETO_BUILDPACKS,
            image_ref=image_ref,
            command=[
                "pack",
                "build",
                image_ref,
                "--builder",
                PAKETO_BUILDER,
                "--path",
                ".",
            ],
        )
        ci_workflow = env.get_template("ci_workflow_paketo.yml.j2").render(
            image_ref=image_ref, builder=PAKETO_BUILDER
        )
    else:
        buildpacks_plan = None
        ci_workflow = env.get_template("ci_workflow.yml.j2").render(
            **plan.context,
            image_ref=image_ref,
            build_strategy=plan.strategy,
        )
    _validate_ci_workflow(ci_workflow)

    env_keys = validate_env_keys(list(analysis.env_keys))
    if config.health_path:
        probe_path = validate_probe_path(config.health_path)
        probe_warning = None
    elif config.framework == "spa":
        probe_path, probe_warning = "/", None
    else:
        probe_path, probe_warning = select_probe_path(analysis.routes)
    probe_path = validate_probe_path(probe_path)

    hadolint_passed = False
    hadolint_warnings: list[str] = []
    if plan.strategy == "byod":
        hadolint_warnings = byod_style_warnings
        hadolint_passed = hadolint_status == "passed"
    elif validate:
        hadolint_passed, hadolint_out = validate_dockerfile_hadolint(dockerfile)
        hadolint_warnings = sorted(set(re.findall(r"\bDL\d+\b", hadolint_out)))
        if not hadolint_passed:
            raise ValueError(f"Hadolint validation failed:\n{hadolint_out}")

    metadata = adapter_metadata(config)
    return Phase1Artifacts(
        framework=config.framework,
        dockerfile=dockerfile,
        ci_workflow=ci_workflow,
        probe_path=probe_path,
        probe_warning=probe_warning,
        env_keys=env_keys,
        dockerignore=dockerignore,
        hadolint_passed=hadolint_passed,
        hadolint_warnings=hadolint_warnings,
        ci_workflow_valid=True,
        support_tier=config.support_tier,
        manager=config.manager,
        byod_validation=byod_validation,
        build_strategy=plan.strategy,
        buildpacks_plan=buildpacks_plan,
        adapter_id=metadata["adapter_id"],
        adapter_version=metadata["adapter_version"],
        prior_kind=plan.prior_kind,
        partial_discovery=plan.partial_discovery,
        adapter_warnings=list(plan.warnings),
    )


def compile_phase2(
    analysis: RepositoryAnalysisResult,
    calibration: CalibrationBounds,
    config: CompilerConfig,
    validate: bool = True,
    phase1: Phase1Artifacts | None = None,
    repo_path: Path | None = None,
    validate_iac: bool = False,
) -> CompiledArtifacts:
    """Phase 2: synthesize calibrated Kubernetes manifests and run validators."""
    if calibration.app_name is not None and calibration.app_name != config.app_name:
        raise ValueError(
            f"Calibration app_name {calibration.app_name!r} does not match "
            f"CompilerConfig app_name {config.app_name!r}"
        )
    if calibration.framework is not None and calibration.framework != config.framework:
        raise ValueError(
            f"Calibration framework {calibration.framework!r} does not match "
            f"CompilerConfig framework {config.framework!r}"
        )

    phase1 = phase1 or compile_phase1(
        analysis, config, validate=validate, repo_path=repo_path
    )
    resources = compute_resource_spec(calibration)
    secret_name = _resource_name(
        config.app_name, config.secret_name or "secrets"
    )
    if config.secret_name is not None:
        secret_name = config.secret_name
    config_map_name = _resource_name(config.app_name, "config")

    config_keys, secret_keys = classify_env_keys(
        phase1.env_keys, explicit_secret_keys=config.secret_keys
    )
    env_entries = build_env_entries(
        phase1.env_keys, explicit_secret_keys=config.secret_keys
    )
    startup_failure_threshold = max(
        3, math.ceil(calibration.delta_t_boot_seconds / _STARTUP_PROBE_PERIOD_SECONDS)
    )

    env = _jinja_env()
    k8s_deployment = env.get_template("k8s_deployment.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        replicas=config.replicas,
        image_ref=image_reference(config.image_repo, config.image_tag),
        port=config.port,
        read_only_root_fs=config.read_only_root_fs,
        resources=resources,
        probe_path=phase1.probe_path,
        env_entries=env_entries,
        config_map_name=config_map_name,
        secret_name=secret_name,
        startup_failure_threshold=startup_failure_threshold,
        calibration_id=calibration.calibration_id,
        calibration_sha256=calibration.artifact_sha256,
        writable_paths=config.writable_paths,
        relaxed_security_context=config.relaxed_security_context,
        n_max=_n_max_for(config),
    )
    k8s_service = env.get_template("k8s_service.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        port=config.port,
    )
    k8s_configmap = env.get_template("k8s_configmap.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        config_map_name=config_map_name,
        config_keys=config_keys,
    )
    k8s_secret = env.get_template("k8s_secret.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        secret_name=secret_name,
        secret_keys=secret_keys,
    )
    k8s_networkpolicy = generate_workload_network_policy(
        app_name=config.app_name,
        namespace=config.namespace,
        port=config.port,
        egress_allowlist=config.network_policy_egress_allowlist,
    )

    secret_warning = None
    if secret_keys:
        secret_warning = (
            "Secret env keys were detected: "
            + ", ".join(secret_keys)
            + ". CloudForge emitted an empty Secret manifest with placeholder keys only; "
            "populate values through your secret manager or `kubectl create secret` "
            "before deployment."
        )

    kubeconform_ok = False
    if validate:
        kubeconform_ok, kube_out = validate_k8s_kubeconform(
            [
                k8s_deployment,
                k8s_service,
                k8s_configmap,
                k8s_secret,
                k8s_networkpolicy,
            ]
        )
        if not kubeconform_ok:
            raise ValueError(f"Kubeconform validation failed:\n{kube_out}")

    iac_bundle = (
        render_bundle(config, calibration, phase1, validate=validate_iac)
        if config.iac_enabled
        else None
    )

    return CompiledArtifacts(
        framework=config.framework,
        dockerfile=phase1.dockerfile,
        ci_workflow=phase1.ci_workflow,
        dockerignore=phase1.dockerignore,
        k8s_deployment=k8s_deployment,
        k8s_service=k8s_service,
        k8s_configmap=k8s_configmap,
        k8s_secret=k8s_secret,
        k8s_networkpolicy=k8s_networkpolicy,
        resources=resources,
        probe_path=phase1.probe_path,
        probe_warning=phase1.probe_warning,
        env_keys=phase1.env_keys,
        config_keys=config_keys,
        secret_keys=secret_keys,
        secret_warning=secret_warning,
        network_policy_warning=workload_network_policy_warning(
            config.network_policy_egress_allowlist
        ),
        calibration_id=calibration.calibration_id,
        calibration_sha256=calibration.artifact_sha256,
        hadolint_passed=phase1.hadolint_passed,
        hadolint_warnings=phase1.hadolint_warnings,
        kubeconform_passed=kubeconform_ok,
        ci_workflow_valid=phase1.ci_workflow_valid,
        support_tier=config.support_tier,
        controller_config=_controller_config(config, phase1.probe_path),
        n_max=_n_max_for(config),
        relaxed_security_context=config.relaxed_security_context,
        build_strategy=phase1.build_strategy,
        buildpacks_plan=phase1.buildpacks_plan,
        adapter_id=phase1.adapter_id,
        adapter_version=phase1.adapter_version,
        prior_kind=phase1.prior_kind,
        partial_discovery=phase1.partial_discovery,
        adapter_warnings=phase1.adapter_warnings,
        terraform_files=iac_bundle.terraform_files if iac_bundle else {},
        helm_files=iac_bundle.helm_files if iac_bundle else {},
        cd_workflow=iac_bundle.cd_workflow if iac_bundle else "",
        iac_validation={
            name: result.as_dict()
            for name, result in (iac_bundle.validation.items() if iac_bundle else [])
        },
        iac_summary=iac_bundle.summary if iac_bundle else {},
        iac_enabled=config.iac_enabled,
    )
