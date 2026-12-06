"""Two-phase Artifact Compiler (Stage 2, artifact-compiler ownership)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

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
_PROBE_PRIORITY = ("/healthz", "/health", "/readyz", "/ping")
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


def _container_command(config: CompilerConfig) -> list[str]:
    if config.framework == "spa":
        return []
    if config.framework == "express":
        return ["node", config.runtime_entrypoint or config.entrypoint]
    if config.framework == "flask":
        return [
            "gunicorn",
            "--bind",
            f"0.0.0.0:{config.port}",
            "--workers",
            "1",
            config.entrypoint,
        ]
    return [
        "uvicorn",
        config.entrypoint,
        "--host",
        "0.0.0.0",
        "--port",
        str(config.port),
        "--workers",
        "1",
        "--no-access-log",
    ]


def _python_install_command(manager: str) -> str:
    if manager == "uv":
        return "pip install --no-cache-dir uv && uv sync --frozen --no-dev"
    if manager == "poetry":
        return (
            "pip install --no-cache-dir poetry && "
            "poetry config virtualenvs.create false && "
            "poetry install --only main --no-interaction"
        )
    if manager == "pyproject":
        return "pip install --no-cache-dir ."
    return "pip install --no-cache-dir -r requirements.txt"


def _node_install_command(manager: str) -> str:
    if manager == "pnpm":
        return "corepack enable && pnpm install --frozen-lockfile"
    if manager == "yarn":
        return "corepack enable && yarn install --frozen-lockfile"
    if manager == "npm":
        return "npm ci"
    return "npm install --omit=dev --no-audit --no-fund"


def _node_build_command(manager: str) -> str:
    if manager == "pnpm":
        return "pnpm run build"
    if manager == "yarn":
        return "yarn build"
    return "npm run build"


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
) -> Phase1Artifacts:
    """Phase 1: synthesize hardened Dockerfile and CI workflow from Stage 1 analysis.

    CI YAML is always parsed with ``yaml.safe_load``. External Hadolint
    execution only runs when ``validate=True`` so unit tests and the wheel
    smoke test never depend on host binaries.
    """
    env = _jinja_env()
    if config.framework == "spa":
        df_template_name = "Dockerfile.spa.j2"
    elif config.framework == "express":
        df_template_name = "Dockerfile.express.j2"
    else:
        df_template_name = "Dockerfile.python.j2"
    image_ref = image_reference(config.image_repo, config.image_tag)
    install_command = (
        _node_install_command(config.manager)
        if config.framework in {"express", "spa"}
        else _python_install_command(config.manager)
    )
    build_command = config.build_command
    if (
        build_command is None
        and config.framework in {"express", "spa"}
        and config.manager in {"npm", "pnpm", "yarn"}
    ):
        build_command = _node_build_command(config.manager)
    base_image = config.base_image
    if base_image is None and config.framework in {"express", "spa"}:
        base_image = "node:22-slim" if config.native_addons else "node:22-alpine"
    dockerfile = env.get_template(df_template_name).render(
        framework=config.framework,
        port=config.port,
        cmd=_container_command(config),
        manager=config.manager,
        install_command=install_command,
        build_command=build_command,
        runtime_entrypoint=config.runtime_entrypoint or config.entrypoint,
        base_image=base_image,
        native_addons=config.native_addons,
    )
    ci_workflow = env.get_template("ci_workflow.yml.j2").render(
        framework=config.framework,
        image_ref=image_ref,
        manager=config.manager,
        install_command=install_command,
        build_command=build_command,
    )
    dockerignore = env.get_template("dockerignore.j2").render()
    _validate_ci_workflow(ci_workflow)

    env_keys = validate_env_keys(list(analysis.env_keys))
    if config.framework == "spa":
        probe_path, probe_warning = "/", None
    else:
        probe_path, probe_warning = select_probe_path(analysis.routes)
    probe_path = validate_probe_path(probe_path)

    hadolint_passed = False
    hadolint_warnings: list[str] = []
    if validate:
        hadolint_passed, hadolint_out = validate_dockerfile_hadolint(dockerfile)
        hadolint_warnings = sorted(set(re.findall(r"\bDL\d+\b", hadolint_out)))
        if not hadolint_passed:
            raise ValueError(f"Hadolint validation failed:\n{hadolint_out}")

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
    )


def compile_phase2(
    analysis: RepositoryAnalysisResult,
    calibration: CalibrationBounds,
    config: CompilerConfig,
    validate: bool = True,
    phase1: Phase1Artifacts | None = None,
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

    phase1 = phase1 or compile_phase1(analysis, config, validate=validate)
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
    )
