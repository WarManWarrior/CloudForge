"""Two-phase Artifact Compiler (Stage 2, artifact-compiler ownership)."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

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

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_PROBE_PRIORITY = ("/healthz", "/health", "/readyz", "/ping")


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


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


def compile_phase1(
    analysis: RepositoryAnalysisResult,
    config: CompilerConfig,
) -> Phase1Artifacts:
    """Phase 1: synthesize hardened Dockerfile and CI workflow from Stage 1 analysis."""
    env = _jinja_env()
    df_template_name = (
        "Dockerfile.express.j2" if config.framework == "express" else "Dockerfile.python.j2"
    )
    dockerfile = env.get_template(df_template_name).render(
        framework=config.framework,
        entrypoint=config.entrypoint,
        port=config.port,
    )
    ci_workflow = env.get_template("ci_workflow.yml.j2").render(
        framework=config.framework,
        image_repo=config.image_repo,
        image_tag=config.image_tag,
    )
    probe_path, probe_warning = select_probe_path(analysis.routes)

    return Phase1Artifacts(
        framework=config.framework,
        dockerfile=dockerfile,
        ci_workflow=ci_workflow,
        probe_path=probe_path,
        probe_warning=probe_warning,
        env_keys=list(analysis.env_keys),
    )


def compile_phase2(
    analysis: RepositoryAnalysisResult,
    calibration: CalibrationBounds,
    config: CompilerConfig,
    validate: bool = True,
) -> CompiledArtifacts:
    """Phase 2: synthesize calibrated Kubernetes manifests and run validators."""
    phase1 = compile_phase1(analysis, config)
    resources = compute_resource_spec(calibration)
    secret_name = config.secret_name or f"{config.app_name}-secrets"

    env = _jinja_env()
    k8s_deployment = env.get_template("k8s_deployment.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        replicas=config.replicas,
        image_repo=config.image_repo,
        image_tag=config.image_tag,
        port=config.port,
        read_only_root_fs=config.read_only_root_fs,
        resources=resources,
        probe_path=phase1.probe_path,
        env_keys=phase1.env_keys,
        secret_name=secret_name,
    )
    k8s_service = env.get_template("k8s_service.yaml.j2").render(
        app_name=config.app_name,
        namespace=config.namespace,
        port=config.port,
    )

    hadolint_ok = False
    kubeconform_ok = False
    if validate:
        hadolint_ok, hadolint_out = validate_dockerfile_hadolint(phase1.dockerfile)
        if not hadolint_ok:
            raise ValueError(f"Hadolint validation failed:\n{hadolint_out}")
        kubeconform_ok, kube_out = validate_k8s_kubeconform([k8s_deployment, k8s_service])
        if not kubeconform_ok:
            raise ValueError(f"Kubeconform validation failed:\n{kube_out}")

    return CompiledArtifacts(
        framework=config.framework,
        dockerfile=phase1.dockerfile,
        ci_workflow=phase1.ci_workflow,
        k8s_deployment=k8s_deployment,
        k8s_service=k8s_service,
        resources=resources,
        probe_path=phase1.probe_path,
        probe_warning=phase1.probe_warning,
        env_keys=phase1.env_keys,
        hadolint_passed=hadolint_ok,
        kubeconform_passed=kubeconform_ok,
    )
