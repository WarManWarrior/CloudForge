"""FastAPI control plane for Sprint 9: auth, projects, pipeline, chat, evidence."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import shutil
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

import httpx
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from cloudforge.control_plane.autoscaler_manager import EcsAutoscalerManager
from cloudforge.control_plane.aws_identity import resolve_host_aws_account_id
from cloudforge.control_plane.aws_verifier import OUTDATED_ROLE, AwsConnectionVerifier
from cloudforge.control_plane.chat import ChatProvider, build_provider
from cloudforge.control_plane.db import Database, utcnow_iso
from cloudforge.control_plane.models import (
    AdminUserUpdate,
    ArtifactOut,
    AwsAccountCreate,
    AwsAccountOut,
    AwsOnboardingOut,
    CapabilitiesOut,
    ChatMessageRequest,
    ChatReplyOut,
    ChatSessionCreate,
    ChatSessionOut,
    DeploymentAutoscalingOut,
    DeploymentAutoscalingUpdate,
    DeploymentCreate,
    DeploymentOut,
    DeploymentScalingEventOut,
    LoginRequest,
    PasswordChange,
    PRCreateOut,
    PRCreateRequest,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    PullRequestOut,
    RegisterRequest,
    RouteIntelligenceOut,
    RunnerEventIn,
    RunOut,
    UserOut,
)
from cloudforge.control_plane.runner import (
    HttpRunnerClient,
    RunnerRequest,
    RunnerResult,
    sha256_text,
)
from cloudforge.control_plane.security import (
    AuthError,
    BodySizeLimitMiddleware,
    RateLimiter,
    RateLimitError,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    clear_auth_cookies,
    create_session_tokens,
    decode_access_token,
    dummy_verify,
    hash_password,
    hash_token,
    is_safe_deep_link,
    rate_limit,
    rate_limited_response,
    require_admin,
    require_csrf,
    require_user,
    set_auth_cookies,
    user_is_active,
    validate_email,
    validate_github_url,
    validate_message,
    validate_password,
    validate_ui_page,
    validate_username,
    verify_password,
)
from cloudforge.control_plane.services import (
    GitHubPRError,
    GitHubPRService,
    clone_repository,
    compatibility_json,
    detect_repository,
    pull_request_files,
    refresh_repository,
)
from cloudforge.control_plane.settings import Settings, is_s3_cfn_template_url
from cloudforge.deploy.deployer import DeploymentRequest, DeploymentRunner
from cloudforge.deploy.terraform_compiler import (
    build_preflight_summary,
    compile_terraform_bundle,
    normalize_fargate_resources,
    project_slug,
)
from cloudforge.sanitize import validate_probe_path

logger = logging.getLogger("cloudforge.control_plane")

_STALE_RUN_AGE = timedelta(hours=2)

UserDep = Annotated[dict[str, Any], Depends(require_user)]
AdminDep = Annotated[dict[str, Any], Depends(require_admin)]
CsrfDep = Annotated[None, Depends(require_csrf)]
PrRateLimitDep = Annotated[
    None, Depends(rate_limit("pr", "pr_rate_limit", "pr_rate_burst"))
]
RunPollRateLimitDep = Annotated[
    None, Depends(rate_limit("run_poll", "run_poll_rate_limit", "run_poll_rate_burst"))
]
AdminRateLimitDep = Annotated[
    None,
    Depends(
        rate_limit(
            "admin",
            "admin_rate_limit",
            "admin_rate_burst",
            user_dependency=require_admin,
        )
    ),
]


def _user_out(user: dict[str, Any]) -> UserOut:
    return UserOut(
        id=user["id"],
        username=user["username"],
        role=user["role"],
        email=user.get("email"),
        full_name=user.get("full_name"),
        is_active=user_is_active(user),
    )


def _clean_full_name(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        raise HTTPException(status_code=422, detail="full_name contains invalid characters")
    return cleaned


def _authenticate_credentials(database: Database, payload: LoginRequest) -> dict[str, Any]:
    identifier = (payload.username or payload.email or "").strip()
    user = database.get_user_by_login(identifier) if identifier else None
    if user is None:
        dummy_verify(payload.password)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(user["password_hash"], payload.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user_is_active(user):
        raise HTTPException(status_code=403, detail="Account is suspended")
    return user


def _resolve_byo_aws_template(
    module_file: Path | None = None,
    *,
    app_root: Path = Path("/app"),
) -> Path:
    filename = "cloudforge-byo-aws-role.yaml"
    module_path = Path(module_file or __file__).resolve()
    candidates = [
        # Source/editable checkout: src/cloudforge/control_plane/app.py -> repo root.
        module_path.parents[3] / "deploy" / "aws" / filename,
        # Installed wheel in the API image: Dockerfile.api copies the template to
        # /app/deploy/aws while the package lives under site-packages.
        app_root / "deploy" / "aws" / filename,
        Path.cwd() / "deploy" / "aws" / filename,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


_BYO_AWS_TEMPLATE = _resolve_byo_aws_template()
_BYO_AWS_TEMPLATE_ENDPOINT = "/api/aws/cloudformation-template"
_PLACEHOLDER_AWS_ACCOUNT_ID = "123456789012"


def _aws_account_out(row: dict[str, Any]) -> AwsAccountOut:
    return AwsAccountOut(
        id=row["id"],
        label=row["label"],
        role_arn=row.get("role_arn"),
        aws_account_id=row.get("aws_account_id"),
        region=row["region"],
        status=row["status"],
        last_error=row.get("last_error"),
        needs_update=(row.get("last_error") or "").startswith(OUTDATED_ROLE),
        last_verified_at=row.get("last_verified_at"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _deployment_out(row: dict[str, Any]) -> DeploymentOut:
    try:
        plan_summary = json.loads(row.get("plan_summary_json") or "{}")
    except json.JSONDecodeError:
        plan_summary = {}
    try:
        outputs = json.loads(row.get("outputs_json") or "{}")
    except json.JSONDecodeError:
        outputs = {}
    try:
        env_vars = json.loads(row.get("env_vars_json") or "{}")
    except json.JSONDecodeError:
        env_vars = {}
    try:
        logs = json.loads(row.get("logs_json") or "[]")
    except json.JSONDecodeError:
        logs = []
    if not isinstance(logs, list):
        logs = []
    return DeploymentOut(
        id=row["id"],
        project_id=row["project_id"],
        aws_account_id=row["aws_account_id"],
        mode=row["mode"],
        status=row["status"],
        region=row["region"],
        cpu=row["cpu"],
        memory=row["memory"],
        desired_count=row["desired_count"],
        container_port=row["container_port"],
        health_check_path=row["health_check_path"],
        env_vars=env_vars if isinstance(env_vars, dict) else {},
        autoscaling_enabled=bool(row.get("autoscaling_enabled", 1)),
        min_tasks=int(row.get("min_tasks", 1)),
        max_tasks=int(row.get("max_tasks", 4)),
        plan_summary=plan_summary,
        outputs=outputs,
        logs=[str(line) for line in logs],
        error_message=row.get("error_message"),
        last_event=row.get("last_event", ""),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        started_at=row.get("started_at"),
        completed_at=row.get("completed_at"),
    )


def _project_environment(project: dict[str, Any]) -> str:
    try:
        config = json.loads(project.get("iac_config_json") or "{}")
    except json.JSONDecodeError:
        config = {}
    environment = config.get("environment", "prod")
    return environment if environment in {"dev", "staging", "prod"} else "prod"


def _deployment_env_vars(deployment: dict[str, Any]) -> dict[str, str]:
    try:
        value = json.loads(deployment.get("env_vars_json") or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _deployment_request(
    settings: Settings,
    deployment: dict[str, Any],
    project: dict[str, Any],
    account: dict[str, Any],
    *,
    generated_dockerfile: str | None = None,
    generated_dockerignore: str | None = None,
) -> DeploymentRequest:
    try:
        diagnostics = json.loads(project.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        diagnostics = {}
    return DeploymentRequest(
        deployment_id=deployment["id"],
        project_id=project["id"],
        project_name=project["name"],
        aws_region=account["region"],
        mode=deployment["mode"],
        cpu=deployment["cpu"],
        memory=deployment["memory"],
        desired_count=deployment["desired_count"],
        container_port=deployment["container_port"],
        health_check_path=deployment["health_check_path"],
        environment=_project_environment(project),
        env_vars=_deployment_env_vars(deployment),
        role_arn=account.get("role_arn"),
        external_id=account.get("external_id"),
        aws_account_id=account.get("aws_account_id"),
        source_dir=_service_root(settings, project),
        workspace_dir=Path(settings.deploy_workspace_root) / deployment["id"],
        validate_external=(
            settings.deploy_external_validation and deployment["mode"] == "dry_run"
        ),
        starter_credit_usd=settings.deploy_starter_credits_usd,
        generated_dockerfile=generated_dockerfile,
        generated_dockerignore=generated_dockerignore,
        had_live_resources=json.loads(deployment.get("outputs_json") or "{}") != {},
        build_strategy=str(diagnostics.get("build_strategy", "native_template")),
    )


def _complete_deployment(
    database: Database,
    deployment_id: str,
    result: Any,
    *,
    success_event: str,
) -> None:
    error = result.error
    last_event = success_event if error is None else (error or "Deployment failed.")
    database.update_deployment(
        deployment_id,
        status=result.status,
        plan_summary_json=json.dumps(result.plan_summary, sort_keys=True),
        outputs_json=json.dumps(result.outputs, sort_keys=True),
        logs_json=json.dumps(result.log, sort_keys=True),
        error_message=error,
        clear_error=error is None,
        last_event=last_event.split("\n\n", 1)[0][:500],
        completed_at=utcnow_iso(),
    )


def _execute_deployment(app: FastAPI, deployment_id: str, user: dict[str, Any]) -> None:
    database: Database = app.state.db
    settings: Settings = app.state.settings

    def fail(message: str) -> None:
        database.update_deployment(
            deployment_id,
            status="failed",
            error_message=message,
            last_event=message[:500],
            completed_at=utcnow_iso(),
        )

    deployment = database.get_deployment(deployment_id, user["id"], is_admin=True)
    if deployment is None:
        return
    project = database.get_project(
        deployment["project_id"], deployment["owner_id"], is_admin=True
    )
    if project is None:
        fail("Project not found for deployment.")
        return
    account = database.get_aws_account(
        deployment["aws_account_id"], deployment["owner_id"]
    )
    if account is None or account.get("role_arn") is None:
        fail("AWS account not found for deployment.")
        return
    database.update_deployment(
        deployment_id,
        status="compiling",
        last_event="Compiling and validating the Terraform bundle.",
        started_at=utcnow_iso(),
        clear_error=True,
    )
    try:
        request = _deployment_request(
            settings,
            deployment,
            project,
            account,
            generated_dockerfile=_latest_generated_artifact(
                database, project, deployment["owner_id"], "Dockerfile"
            ),
            generated_dockerignore=_latest_generated_artifact(
                database, project, deployment["owner_id"], ".dockerignore"
            ),
        )
        runner: DeploymentRunner = app.state.deployment_runner
        result = runner.execute(request)
        _complete_deployment(
            database,
            deployment_id,
            result,
            success_event=(
                "Deployment is live."
                if result.status == "live"
                else "Dry run complete; review the plan before going live."
            ),
        )
    except Exception:  # noqa: BLE001 - background task must persist a failure
        logger.exception("deployment execution failed", extra={"deployment_id": deployment_id})
        fail("Deployment failed unexpectedly. Use the deployment id when requesting support.")


def _destroy_deployment(app: FastAPI, deployment_id: str, user: dict[str, Any]) -> None:
    database: Database = app.state.db
    settings: Settings = app.state.settings

    def fail(message: str) -> None:
        database.update_deployment(
            deployment_id,
            status="failed",
            error_message=message,
            last_event=message[:500],
            completed_at=utcnow_iso(),
        )

    deployment = database.get_deployment(deployment_id, user["id"], is_admin=True)
    if deployment is None:
        return
    project = database.get_project(
        deployment["project_id"], deployment["owner_id"], is_admin=True
    )
    account = database.get_aws_account(
        deployment["aws_account_id"], deployment["owner_id"]
    )
    if project is None or account is None or account.get("role_arn") is None:
        fail("Project or AWS account is no longer available.")
        return
    database.update_deployment(
        deployment_id,
        status="destroying",
        last_event="Tearing down AWS resources.",
        clear_error=True,
    )
    try:
        request = _deployment_request(settings, deployment, project, account)
        runner: DeploymentRunner = app.state.deployment_runner
        result = runner.destroy(request)
        _complete_deployment(
            database,
            deployment_id,
            result,
            success_event="Deployment resources were destroyed.",
        )
        if result.status == "destroyed":
            database.delete_deployment_autoscaler_state(deployment_id)
    except Exception:  # noqa: BLE001 - background task must persist a failure
        logger.exception("deployment teardown failed", extra={"deployment_id": deployment_id})
        fail("Teardown failed unexpectedly. Use the deployment id when requesting support.")


def _is_aws_account_id(value: str) -> bool:
    return len(value) == 12 and value.isascii() and value.isdigit()


def _resolve_cloudforge_account_id(
    requested: str | None, settings: Settings
) -> tuple[str | None, bool]:
    """Resolve the host account, preferring an explicit user override.

    Returns ``(account_id, auto_detected)``. The environment is never used as a
    fallback; production deployments rely on STS auto-detection instead.
    """

    if requested is not None:
        candidate = re.sub(r"[\s-]+", "", requested)
        if not candidate:
            return None, False
        if not _is_aws_account_id(candidate):
            raise HTTPException(
                status_code=400,
                detail="account_id must be a 12 digit AWS account ID",
            )
        if candidate == _PLACEHOLDER_AWS_ACCOUNT_ID:
            raise HTTPException(
                status_code=400,
                detail=(
                    "account_id must be a real 12 digit AWS account ID, not the "
                    f"{_PLACEHOLDER_AWS_ACCOUNT_ID} placeholder"
                ),
            )
        return candidate, False

    detected = resolve_host_aws_account_id(settings)
    if detected:
        return detected, True
    return None, False


def _status_from_report(report: dict[str, Any]) -> str:
    code = report.get("diagnostic_code", "unsupported")
    if code in {"blocked_unsafe", "requires_builder_or_dockerfile", "unsupported"}:
        return str(code)
    return "ready"


def _project_diagnostics(project: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(project.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _service_root(settings: Settings, project: dict[str, Any]) -> Path:
    """Folder of the chosen service, or the repository root.

    Checked on every use: a refreshed repository could have replaced the
    folder with a symlink that points outside this project.
    """

    root = Path(settings.workspace_root) / project["id"]
    service_path = _project_diagnostics(project).get("service_path")
    if not service_path or service_path == ".":
        return root
    service_root = root / str(service_path)
    if not service_root.resolve().is_relative_to(root.resolve()):
        raise ValueError("the chosen service folder leaves the repository")
    return service_root


def _project_container_port(project: dict[str, Any]) -> int:
    """Detected Stage 1 port, honouring a project override, else 8000."""

    try:
        diagnostics = json.loads(project.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        diagnostics = {}
    for value in (project.get("port_override"), diagnostics.get("port")):
        try:
            port = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if 1 <= port <= 65535:
            return port
    return 8000


def _project_health_path(project: dict[str, Any]) -> str:
    """The project's health path, honouring an override, else /health."""

    value = project.get("health_path_override") or _project_diagnostics(project).get(
        "health_path"
    )
    return str(value or "/health")


def _has_aws_resources(settings: Settings, row: dict[str, Any]) -> bool:
    """True when deleting the record would lose track of running resources."""

    if row["mode"] != "live" or row["status"] == "destroyed":
        return False
    if row["status"] in {"live", "applying", "destroying"}:
        return True
    state = Path(settings.deploy_workspace_root) / row["id"] / "terraform.tfstate"
    try:
        return bool(json.loads(state.read_text(encoding="utf-8")).get("resources"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError, AttributeError):
        # An unreadable state file may still describe real resources.
        return True


def _latest_generated_artifact(
    database: Database, project: dict[str, Any], owner_id: str, name: str
) -> str | None:
    """A file produced by the project's newest pipeline run, if any."""

    runs = database.list_project_runs(project["id"], owner_id, is_admin=True, limit=5)
    for run in runs:
        for artifact in database.list_artifacts(run["id"], owner_id, is_admin=True):
            if artifact.get("name") == name and artifact.get("content"):
                return str(artifact["content"])
    return None


def _cloudformation_quick_create_url(
    settings: Settings, region: str, external_id: str, cloudforge_account_id: str
) -> str | None:
    """Build the pre-filled console URL only for an S3-hosted template."""

    template = (settings.cfn_template_url or "").strip()
    if not is_s3_cfn_template_url(template):
        return None
    encoded_template = quote(template, safe="")
    encoded_external_id = quote(external_id, safe="")
    encoded_account_id = quote(cloudforge_account_id, safe="")
    return (
        f"https://{region}.console.aws.amazon.com/cloudformation/home?region={region}"
        f"#/stacks/quickcreate?templateURL={encoded_template}"
        f"&stackName=cloudforge-deployer"
        f"&param_CloudForgeAccountId={encoded_account_id}"
        f"&param_ExternalId={encoded_external_id}"
    )


def _project_out(row: dict[str, Any]) -> ProjectOut:
    try:
        compatibility = json.loads(row.get("compatibility_json") or "{}")
    except json.JSONDecodeError:
        compatibility = {}
    try:
        support_diagnostics = json.loads(row.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        support_diagnostics = {}
    try:
        egress_allowlist = json.loads(
            row.get("network_policy_egress_json") or "[]"
        )
    except json.JSONDecodeError:
        egress_allowlist = []
    try:
        iac_config = json.loads(row.get("iac_config_json") or "{}")
    except json.JSONDecodeError:
        iac_config = {}
    return ProjectOut(
        id=row["id"],
        name=row["name"],
        repo_url=row["repo_url"],
        source_kind=row.get("source_kind", "github"),
        framework=row["framework"],
        status=row["status"],
        support_tier=row.get("support_tier", "tier1_native"),
        support_diagnostics=support_diagnostics,
        stateless_confirmed=bool(row.get("stateless_confirmed", 0)),
        relaxed_security_context=bool(row.get("relaxed_security_context", 0)),
        port_override=row.get("port_override"),
        health_path_override=row.get("health_path_override"),
        compatibility=compatibility,
        network_policy_egress_allowlist=egress_allowlist,
        iac_enabled=bool(row.get("iac_enabled", 1)),
        aws_region=iac_config.get("aws_region", "us-east-1"),
        environment=iac_config.get("environment", "prod"),
        hostname=iac_config.get("hostname"),
        oidc_role_arn=iac_config.get("oidc_role_arn"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _pr_branch(run_id: str) -> str:
    return f"cloudforge/run-{run_id[:8]}"


def _run_pr_files(
    project: dict[str, Any], artifacts: list[dict[str, Any]], *, include_iac: bool
) -> dict[str, str]:
    return pull_request_files(
        artifacts,
        include_iac=include_iac,
        service_path=_project_diagnostics(project).get("service_path"),
    )


def _pull_request_out(run: dict[str, Any]) -> PullRequestOut | None:
    record = json.loads(run.get("pull_request_json") or "null")
    return PullRequestOut(**record) if record else None


def _seconds_since(timestamp: str) -> float:
    return (datetime.now(UTC) - datetime.fromisoformat(timestamp)).total_seconds()


def _verify_account(database: Database, settings: Settings, row: dict[str, Any]) -> str | None:
    """Check a connected role against AWS and save the result. Returns what is wrong."""

    verified, error = AwsConnectionVerifier(settings.aws_verify_mode).verify(
        row["role_arn"],
        row["external_id"],
        row["region"],
        expected_account_id=row.get("aws_account_id"),
    )
    database.update_aws_account_verification(
        row["id"],
        row["owner_id"],
        status="verified" if verified else "error",
        last_error=error,
        last_verified_at=utcnow_iso() if verified else None,
    )
    return None if verified else error or "AWS could not verify this role."


def _run_out(row: dict[str, Any]) -> RunOut:
    return RunOut(
        id=row["id"],
        project_id=row["project_id"],
        status=row["status"],
        stage=row["stage"],
        execution_mode=row["execution_mode"],
        metric_source=row["metric_source"],
        support_tier=row.get("support_tier", "tier1_native"),
        phase1_fallback=bool(row.get("phase1_fallback", 0)),
        startup_diagnostic=row.get("startup_diagnostic"),
        diagnostic_code=row.get("diagnostic_code"),
        error_id=row["error_id"],
        pull_request=_pull_request_out(row),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _artifact_out(row: dict[str, Any]) -> ArtifactOut:
    try:
        validator_status = json.loads(row.get("validator_status_json") or "{}")
    except json.JSONDecodeError:
        validator_status = {}
    return ArtifactOut(
        id=row["id"],
        run_id=row["run_id"],
        name=row["name"],
        path=row.get("path", ""),
        content=row["content"],
        sha256=row["sha256"],
        media_type=row["media_type"],
        created_at=row["created_at"],
        validator_status=validator_status,
    )


def _is_admin(user: dict[str, Any]) -> bool:
    return user["role"] == "admin"


def _project_or_404(db: Database, project_id: str, user: dict[str, Any]) -> dict[str, Any]:
    project = db.get_project(project_id, user["id"], is_admin=_is_admin(user))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _run_or_404(db: Database, run_id: str, user: dict[str, Any]) -> dict[str, Any]:
    run = db.get_run(run_id, user["id"], is_admin=_is_admin(user))
    if run is None:
        raise HTTPException(status_code=404, detail="Pipeline run not found")
    return run


def _gate_summary(db: Database, project_id: str, user: dict[str, Any]) -> dict[str, str]:
    summary = {}
    for gate in ("A", "B", "C", "D"):
        row = db.get_gate_evidence(
            project_id, gate, user["id"], is_admin=_is_admin(user)
        )
        if row is not None:
            summary[gate] = row["execution_mode"]
    return summary


def _chat_context(
    db: Database,
    project: dict[str, Any],
    user: dict[str, Any],
    *,
    research_ui: bool = True,
) -> dict[str, Any]:
    runs = db.list_runs(user["id"], is_admin=_is_admin(user), limit=20)
    project_runs = [run for run in runs if run["project_id"] == project["id"]]
    latest = project_runs[0] if project_runs else None
    try:
        compatibility = json.loads(project.get("compatibility_json") or "{}")
    except json.JSONDecodeError:
        compatibility = {}
    context: dict[str, Any] = {
        "project_id": project["id"],
        "project_name": project["name"],
        "framework": project["framework"],
        "project_status": project["status"],
        "run_id": latest["id"] if latest else None,
        "run_status": latest["status"] if latest else None,
        "compatibility": compatibility,
        "research_ui": research_ui,
    }
    if research_ui:
        context["gate_summary"] = _gate_summary(db, project["id"], user)
    return context


def _pipeline_failure_detail(reason: str | None) -> str:
    if not reason:
        return "Pipeline failed."
    lines = [line.strip() for line in reason.splitlines() if line.strip()]
    return f"Pipeline failed: {(lines[-1] if lines else reason)[:400]}"


def _execute_run(
    app: FastAPI,
    run_id: str,
    project: dict[str, Any],
    user: dict[str, Any],
) -> None:
    db: Database = app.state.db
    settings: Settings = app.state.settings
    db.update_run(run_id, status="running", stage="analyzing")
    try:
        diagnostics = json.loads(project.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        diagnostics = {}
    support_tier = project.get("support_tier", "tier1_native")
    if support_tier == "tier3_phase1_only":
        framework = "spa"
    else:
        framework = project["framework"] or "byod"
    try:
        iac_config = json.loads(project.get("iac_config_json") or "{}")
    except json.JSONDecodeError:
        iac_config = {}
    try:
        repo_path = _service_root(settings, project)
    except ValueError as exc:
        db.update_run(
            run_id,
            status="failed",
            stage="failed",
            startup_diagnostic=str(exc),
        )
        db.add_pipeline_event(
            run_id,
            user["id"],
            "failed",
            "failed",
            "The chosen service folder is no longer inside the repository.",
            "phase1_only",
            "not_measured",
        )
        return
    request = RunnerRequest(
        run_id=run_id,
        project_id=project["id"],
        owner_id=user["id"],
        repo_path=str(repo_path),
        repo_url=project["repo_url"],
        app_name=project_slug(project["name"], max_length=40),
        framework=framework,  # type: ignore[arg-type]
        mode=settings.runner_mode,
        support_tier=support_tier,  # type: ignore[arg-type]
        manager=diagnostics.get("manager", "requirements"),
        native_addons=list(diagnostics.get("native_addons") or []),
        writable_paths=list(diagnostics.get("writable_paths") or ["/tmp"]),
        stateless_confirmed=bool(project.get("stateless_confirmed", 0)),
        relaxed_security_context=bool(project.get("relaxed_security_context", 0)),
        port=project.get("port_override") or diagnostics.get("port") or 8000,
        health_path=project.get("health_path_override")
        or diagnostics.get("health_path")
        or "/healthz",
        typescript_build=bool(diagnostics.get("typescript_build", False)),
        runtime_entrypoint=diagnostics.get("runtime_entrypoint"),
        app_entrypoint=diagnostics.get("app_entrypoint"),
        entrypoint_factory=bool(diagnostics.get("entrypoint_factory", False)),
        python_path=diagnostics.get("python_path") or ".",
        startup_warnings=list(diagnostics.get("startup_warnings") or []),
        adapter_id=diagnostics.get("adapter_id", "legacy"),
        adapter_version=diagnostics.get("adapter_version", "0"),
        build_strategy=diagnostics.get("build_strategy", "native_template"),
        warmup_seconds=float(diagnostics.get("warmup_seconds", 5.0)),
        backing_services=list(diagnostics.get("backing_services") or []),
        iac_enabled=bool(project.get("iac_enabled", 1)),
        aws_region=iac_config.get("aws_region", "us-east-1"),
        environment=iac_config.get("environment", "prod"),
        hostname=iac_config.get("hostname"),
        oidc_role_arn=iac_config.get("oidc_role_arn"),
        github_repo=project.get("repo_url"),
        state_bucket=iac_config.get("state_bucket"),
        state_lock_table=iac_config.get("state_lock_table"),
        waf_enabled=bool(iac_config.get("waf_enabled", True)),
        network_policy_egress_allowlist=json.loads(
            project.get("network_policy_egress_json") or "[]"
        ),
    )
    try:
        result: RunnerResult = app.state.runner_client.start_run(request)
        for artifact in result.artifacts:
            db.add_artifact(
                run_id,
                user["id"],
                artifact.name,
                artifact.content,
                sha256_text(artifact.content),
                artifact.media_type,
                path=artifact.path,
                validator_status=artifact.validator_status,
            )
        db.update_run_mode(run_id, result.execution_mode, result.metric_source)
        db.save_route_report(
            run_id,
            user["id"],
            result.route_intelligence,
            result.calibration_summary,
            result.execution_mode,
            result.metric_source,
        )
        for evidence in result.gate_evidence:
            db.add_gate_evidence(
                project["id"],
                user["id"],
                evidence.gate,
                evidence.content,
                sha256_text(evidence.content),
                evidence.execution_mode,
                evidence.metric_source,
            )
        for warning_index, warning in enumerate(result.warnings, start=1):
            db.add_artifact(
                run_id,
                user["id"],
                f"warning-{warning_index}.txt",
                warning,
                sha256_text(warning),
                "text/plain",
            )
        db.update_run(
            run_id,
            status=result.status,
            stage=result.stage,
            error_id=result.error_id,
            support_tier=result.support_tier,
            phase1_fallback=result.phase1_fallback,
            startup_diagnostic=result.startup_diagnostic,
            diagnostic_code=result.diagnostic_code,
        )
        detail = (
            "Phase 1 fallback: sandbox boot failed; no calibration was measured."
            if result.phase1_fallback
            else (
                "Pipeline completed."
                if result.status == "completed"
                else _pipeline_failure_detail(result.startup_diagnostic)
            )
        )
        db.add_pipeline_event(
            run_id,
            user["id"],
            "complete",
            result.status,
            detail,
            result.execution_mode,
            result.metric_source,
        )
    except Exception as exc:
        error_id = str(uuid.uuid4())
        logger.exception("pipeline run failed", extra={"error_id": error_id, "run_id": run_id})
        detail = "Pipeline failed. Use the error ID when requesting support."
        if isinstance(exc, httpx.TimeoutException):
            detail = "The runner took too long to answer. Try again, or check its logs."
        elif isinstance(exc, httpx.TransportError):
            detail = "The runner service can't be reached. Check that it is running."
        db.update_run(
            run_id,
            status="failed",
            stage="failed",
            error_id=error_id,
            startup_diagnostic=detail,
        )
        failed_run = db.get_run(run_id, user["id"], is_admin=True)
        if failed_run is not None:
            db.add_pipeline_event(
                run_id,
                user["id"],
                "failed",
                "failed",
                detail,
                failed_run["execution_mode"],
                failed_run["metric_source"],
            )


def create_app(
    settings: Settings | None = None,
    *,
    db: Database | None = None,
    runner_client: Any | None = None,
    chat_provider: ChatProvider | None = None,
    deployment_runner: Any | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()
    database = db or Database(settings.db_path)
    database.initialize()
    app = FastAPI(
        title="CloudForge Control Plane",
        version="0.1.0",
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        openapi_url="/openapi.json" if settings.debug else None,
    )
    app.state.settings = settings
    app.state.db = database
    app.state.rate_limiter = RateLimiter()
    app.state.runner_client = runner_client or HttpRunnerClient(settings)
    app.state.chat_provider = chat_provider or build_provider(settings)
    app.state.deployment_runner = deployment_runner or DeploymentRunner(
        terraform_bin=settings.deploy_terraform_bin,
        timeout_seconds=settings.deploy_timeout_seconds,
    )
    app.state.clone_repository = clone_repository
    app.state.refresh_repository = refresh_repository
    app.state.pr_service = GitHubPRService()

    @app.on_event("startup")
    def _close_interrupted_work() -> None:
        # Runs and deployments execute inside this process, so anything still
        # marked active when it starts was cut off by the previous shutdown.
        runs, deployments = database.fail_interrupted_work()
        if runs or deployments:
            logger.warning(
                "marked %d runs and %d deployments as interrupted", runs, deployments
            )

    autoscaler_manager = EcsAutoscalerManager(database, settings)
    app.state.autoscaler_manager = autoscaler_manager
    if settings.ecs_autoscaler_enabled:

        @app.on_event("startup")
        def _start_ecs_autoscaler() -> None:
            autoscaler_manager.start()

        @app.on_event("shutdown")
        def _stop_ecs_autoscaler() -> None:
            autoscaler_manager.stop()

    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", settings.csrf_header, "Authorization"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Never echo rejected input values (passwords, PATs, tokens).
        errors = [
            {
                "loc": list(error.get("loc", [])),
                "msg": error.get("msg", "Invalid input"),
                "type": error.get("type", "value_error"),
            }
            for error in exc.errors()
        ]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(RateLimitError)
    async def _rate_limited(request: Request, exc: RateLimitError) -> JSONResponse:
        return rate_limited_response(exc.retry)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        error_id = str(uuid.uuid4())
        logger.exception("unhandled control-plane error", extra={"error_id": error_id})
        return JSONResponse(
            {"error_id": error_id, "message": "Internal server error"},
            status_code=500,
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health")
    def health() -> dict[str, str]:
        """Container health probe alias (compose + image HEALTHCHECK)."""

        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        with database.connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "ready"}

    @app.post("/internal/runs/{run_id}/events", status_code=202)
    def runner_event(
        run_id: str,
        payload: RunnerEventIn,
        token: str | None = Header(default=None, alias=settings.runner_token_header),
    ) -> dict[str, str]:
        expected = settings.runner_token_value()
        if not token or not secrets.compare_digest(expected, token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        run = database.get_run(run_id, "", is_admin=True)
        if run is None:
            raise HTTPException(status_code=404, detail="Run not found")
        if payload.stage not in {
            "queued",
            "stage1",
            "stage2_phase1",
            "stage3a",
            "stage3b",
            "stage2_phase2",
            "complete",
            "failed",
        }:
            raise HTTPException(status_code=422, detail="Unknown pipeline stage")
        database.update_run(
            run_id,
            status="running" if payload.status in {"started", "completed", "simulated"} else None,
            stage=payload.stage,
            error_id=None,
        )
        database.update_run_mode(run_id, payload.execution_mode, payload.metric_source)
        database.add_pipeline_event(
            run_id,
            run["owner_id"],
            payload.stage,
            payload.status,
            payload.detail,
            payload.execution_mode,
            payload.metric_source,
        )
        return {"status": "accepted"}

    @app.post("/api/auth/register", response_model=UserOut, status_code=201)
    def register(
        payload: RegisterRequest, response: Response, request: Request
    ) -> UserOut:
        try:
            password = validate_password(payload.password)
            email = validate_email(payload.email) if payload.email else None
            username = validate_username(payload.username) if payload.username else None
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if username is None:
            if email is None:
                raise HTTPException(
                    status_code=422, detail="username or email is required"
                )
            if len(email) > 64:
                raise HTTPException(
                    status_code=422,
                    detail="email is too long for username; provide a username",
                )
            username = email
        full_name = _clean_full_name(payload.full_name)
        if database.get_user_by_username(username) is not None:
            raise HTTPException(status_code=409, detail="Username already exists")
        if email is not None and database.get_user_by_email(email) is not None:
            raise HTTPException(status_code=409, detail="Email already exists")
        user = database.create_user(
            username,
            hash_password(password),
            "user",
            email=email,
            full_name=full_name,
        )
        access, refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, refresh, csrf, settings)
        database.log_audit(
            user["id"], "user.register", username, request.client.host if request.client else None
        )
        return _user_out(user)

    @app.post("/api/auth/login", response_model=UserOut)
    def login(payload: LoginRequest, response: Response, request: Request) -> UserOut:
        user = _authenticate_credentials(database, payload)
        access, refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, refresh, csrf, settings)
        database.log_audit(
            user["id"],
            "user.login",
            user["username"],
            request.client.host if request.client else None,
        )
        return _user_out(user)

    @app.post("/api/admin/login", response_model=UserOut)
    def admin_login(payload: LoginRequest, response: Response, request: Request) -> UserOut:
        user = _authenticate_credentials(database, payload)
        if user["role"] != "admin":
            raise HTTPException(status_code=403, detail="Administrator access required")
        access, refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, refresh, csrf, settings)
        database.log_audit(
            user["id"],
            "admin.login",
            user["username"],
            request.client.host if request.client else None,
        )
        return _user_out(user)

    @app.post("/api/auth/refresh", response_model=UserOut)
    def refresh(request: Request, response: Response) -> UserOut:
        token = request.cookies.get(settings.refresh_token_cookie)
        if not token:
            raise HTTPException(status_code=401, detail="Refresh token required")
        row = database.get_refresh_token(hash_token(token))
        if row is None or row["revoked"]:
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now().astimezone():
            raise HTTPException(status_code=401, detail="Refresh token expired")
        user = database.get_user_by_id(row["user_id"])
        if user is None or not user_is_active(user):
            raise HTTPException(status_code=401, detail="User is disabled")
        database.revoke_refresh_token(row["token_hash"])
        access, new_refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, new_refresh, csrf, settings)
        return _user_out(user)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, str]:
        user_id: str | None = None
        access = request.cookies.get(settings.access_token_cookie)
        if access:
            try:
                user_id = str(decode_access_token(access, settings)["sub"])
            except (AuthError, KeyError):
                user_id = None
        token = request.cookies.get(settings.refresh_token_cookie)
        if token:
            row = database.get_refresh_token(hash_token(token))
            if row is not None:
                user_id = user_id or str(row["user_id"])
                database.revoke_refresh_token(hash_token(token))
        if user_id:
            # Invalidate every access JWT already issued to this user and all
            # outstanding refresh tokens, so a pre-logout cookie jar is dead.
            database.bump_token_version(user_id)
            database.revoke_all_refresh_tokens(user_id)
        clear_auth_cookies(response, settings)
        return {"status": "logged_out"}

    @app.get("/api/auth/me", response_model=UserOut)
    def me(user: UserDep) -> UserOut:
        return _user_out(user)

    @app.get("/api/capabilities", response_model=CapabilitiesOut)
    def capabilities(user: UserDep) -> CapabilitiesOut:
        return CapabilitiesOut(
            research_ui=settings.research_ui,
            live_deployments_enabled=settings.deploy_mode == "live",
        )

    @app.post("/api/auth/password")
    def change_password(
        payload: PasswordChange,
        request: Request,
        response: Response,
        user: UserDep,
        _: CsrfDep,
    ) -> dict[str, str]:
        """Change the password and sign out every other session."""
        current = payload.current_password.get_secret_value()
        new = payload.new_password.get_secret_value()
        row = database.get_user_by_id(user["id"])
        if row is None or not verify_password(row["password_hash"], current):
            # Not a 401: the session is fine, so the client must not sign out.
            raise HTTPException(status_code=403, detail="Current password is incorrect")
        if new == current:
            raise HTTPException(
                status_code=422, detail="Choose a password you are not using now"
            )
        try:
            password_hash = hash_password(new)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        database.update_user_password(user["id"], password_hash)
        database.bump_token_version(user["id"])
        database.revoke_all_refresh_tokens(user["id"])
        refreshed = database.get_user_by_id(user["id"])
        access, refresh_token, csrf = create_session_tokens(
            database, refreshed or row, settings
        )
        set_auth_cookies(response, access, refresh_token, csrf, settings)
        database.log_audit(
            user["id"],
            "user.password_change",
            user["username"],
            request.client.host if request.client else None,
        )
        return {"status": "updated"}

    @app.get("/api/aws/onboarding", response_model=AwsOnboardingOut)
    def aws_onboarding(
        user: UserDep,
        region: str = Query(
            default="ap-southeast-2", pattern=r"^[a-z]{2}(?:-[a-z]+)+-\d$"
        ),
        account_id: str | None = Query(default=None, max_length=32),
    ) -> AwsOnboardingOut:
        pending = database.get_pending_aws_onboarding(user["id"], region)
        if pending is None:
            external_id = f"cf-ext-{secrets.token_hex(16)}"
            pending = database.create_pending_aws_onboarding(
                user["id"], region, external_id
            )
        cloudforge_account_id, auto_detected = _resolve_cloudforge_account_id(
            account_id, settings
        )
        return AwsOnboardingOut(
            external_id=pending["external_id"],
            region=region,
            cloudforge_account_id=cloudforge_account_id,
            account_id_auto_detected=auto_detected,
            quick_create_url=(
                _cloudformation_quick_create_url(
                    settings,
                    region,
                    pending["external_id"],
                    cloudforge_account_id,
                )
                if cloudforge_account_id
                else None
            ),
            template_url=_BYO_AWS_TEMPLATE_ENDPOINT,
        )

    @app.get("/api/aws/cloudformation-template")
    def aws_cloudformation_template() -> Response:
        template = _BYO_AWS_TEMPLATE
        if not template.is_file():
            template = (
                Path.cwd() / "deploy" / "aws" / "cloudforge-byo-aws-role.yaml"
            )
        if not template.is_file():
            raise HTTPException(status_code=404, detail="CloudFormation template not available")
        return Response(
            content=template.read_text(encoding="utf-8"),
            media_type="text/yaml",
            headers={
                "Content-Disposition": (
                    'attachment; filename="cloudforge-byo-aws-role.yaml"'
                )
            },
        )

    @app.get("/api/aws/accounts", response_model=list[AwsAccountOut])
    def aws_accounts(user: UserDep) -> list[AwsAccountOut]:
        return [
            _aws_account_out(row) for row in database.list_aws_accounts(user["id"])
        ]

    @app.post("/api/aws/accounts", response_model=AwsAccountOut, status_code=201)
    def create_aws_account(
        payload: AwsAccountCreate, user: UserDep, _: CsrfDep
    ) -> AwsAccountOut:
        aws_account_id = payload.role_arn.split(":")[4]
        verified, error = AwsConnectionVerifier(settings.aws_verify_mode).verify(
            payload.role_arn,
            payload.external_id,
            payload.region,
            expected_account_id=aws_account_id,
        )
        status = "verified" if verified else "error"
        last_verified_at = utcnow_iso() if verified else None
        pending = database.find_pending_aws_onboarding_by_external_id(
            user["id"], payload.external_id
        )
        if pending is not None:
            database.update_aws_account_connection(
                pending["id"],
                user["id"],
                label=payload.label,
                role_arn=payload.role_arn,
                aws_account_id=aws_account_id,
                region=payload.region,
                external_id=payload.external_id,
                status=status,
                last_error=error,
                last_verified_at=last_verified_at,
            )
            row = database.get_aws_account(pending["id"], user["id"])
        else:
            row = database.create_aws_account(
                user["id"],
                label=payload.label,
                role_arn=payload.role_arn,
                aws_account_id=aws_account_id,
                region=payload.region,
                external_id=payload.external_id,
                status=status,
                last_error=error,
                last_verified_at=last_verified_at,
            )
        if row is None:
            raise HTTPException(status_code=500, detail="AWS account save failed")
        return _aws_account_out(row)

    @app.post(
        "/api/aws/accounts/{account_id}/verify", response_model=AwsAccountOut
    )
    def verify_aws_account(
        account_id: str, user: UserDep, _: CsrfDep
    ) -> AwsAccountOut:
        row = database.get_aws_account(account_id, user["id"])
        if row is None:
            raise HTTPException(status_code=404, detail="AWS account not found")
        if not row.get("role_arn") or not row.get("external_id") or not row.get("region"):
            raise HTTPException(status_code=400, detail="AWS account has no role to verify")
        _verify_account(database, settings, row)
        updated = database.get_aws_account(account_id, user["id"])
        if updated is None:
            raise HTTPException(status_code=404, detail="AWS account not found")
        return _aws_account_out(updated)

    @app.delete("/api/aws/accounts/{account_id}")
    def delete_aws_account(
        account_id: str, user: UserDep, _: CsrfDep
    ) -> dict[str, str]:
        # The deployments go with the account, and with them the only way to tear
        # their AWS resources down.
        if any(
            row["aws_account_id"] == account_id and _has_aws_resources(settings, row)
            for row in database.list_deployments(user["id"], limit=-1)
        ):
            raise HTTPException(
                status_code=409,
                detail="Tear down this account's live deployments before removing it.",
            )
        if not database.delete_aws_account(account_id, user["id"]):
            raise HTTPException(status_code=404, detail="AWS account not found")
        return {"status": "deleted"}

    @app.get("/api/projects/{project_id}/deployments/preflight")
    def deployment_preflight(
        project_id: str,
        user: UserDep,
        deployment_id: str | None = Query(default=None, max_length=128),
        cpu: int | None = Query(default=None, ge=256, le=16384),
        memory: int | None = Query(default=None, ge=512, le=122880),
        desired_count: int = Query(default=1, ge=1, le=10),
        max_tasks: int | None = Query(default=None, ge=1, le=10),
        aws_account_id: str | None = Query(default=None, max_length=128),
        container_port: int | None = Query(default=None, ge=1, le=65535),
        health_check_path: str | None = Query(default=None, min_length=1, max_length=200),
    ) -> dict[str, Any]:
        project = _project_or_404(database, project_id, user)
        resolved_port = container_port or _project_container_port(project)
        health_check_path = health_check_path or _project_health_path(project)
        try:
            validate_probe_path(health_check_path)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if cpu is not None and memory is None:
            resolved_cpu, resolved_memory = normalize_fargate_resources(cpu, None)
        else:
            resolved_cpu, resolved_memory = normalize_fargate_resources(
                cpu if cpu is not None else settings.deploy_default_cpu,
                memory if memory is not None else settings.deploy_default_memory,
            )
        try:
            iac_config = json.loads(project.get("iac_config_json") or "{}")
        except json.JSONDecodeError:
            iac_config = {}
        # A deployment always runs in the account's region, so preview that one.
        region = iac_config.get("aws_region", "us-east-1")
        if aws_account_id is not None:
            account = database.get_aws_account(aws_account_id, user["id"])
            if account is None:
                raise HTTPException(status_code=404, detail="AWS account not found")
            region = account["region"]
        bundle = compile_terraform_bundle(
            project_name=project["name"],
            project_id=project["id"],
            deployment_id=deployment_id or project["id"],
            aws_region=region,
            cpu=resolved_cpu,
            memory=resolved_memory,
            desired_count=desired_count,
            container_port=resolved_port,
            health_check_path=health_check_path,
            environment=iac_config.get("environment", "prod"),
        )
        return build_preflight_summary(
            bundle,
            starter_credit_usd=settings.deploy_starter_credits_usd,
            max_tasks=max_tasks,
        ).as_dict()

    @app.post(
        "/api/projects/{project_id}/deployments",
        response_model=DeploymentOut,
        status_code=202,
    )
    def create_deployment(
        project_id: str,
        payload: DeploymentCreate,
        background_tasks: BackgroundTasks,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> DeploymentOut:
        project = _project_or_404(database, project_id, user)
        if project["status"] != "ready":
            raise HTTPException(
                status_code=409,
                detail="Project is not ready for deployment.",
            )
        if _project_diagnostics(project).get("diagnostic_code") == "requires_selection":
            raise HTTPException(
                status_code=409,
                detail="Choose which service to deploy in the project settings first.",
            )
        account = database.get_aws_account(payload.aws_account_id, user["id"])
        if account is None:
            raise HTTPException(status_code=404, detail="AWS account not found")
        if account["status"] != "verified" or not account.get("role_arn"):
            raise HTTPException(
                status_code=409,
                detail="AWS account must be verified before deploying.",
            )
        requested_mode = payload.mode or settings.deploy_mode
        if requested_mode == "live" and settings.deploy_mode != "live":
            raise HTTPException(
                status_code=409,
                detail="Live deployments are disabled; set CLOUDFORGE_DEPLOY_MODE=live.",
            )
        # The role may have changed, or be from an older template, since it was
        # verified. Finding out here costs a second; finding out from Terraform
        # leaves half a deployment behind.
        problem = _verify_account(database, settings, account)
        if problem:
            raise HTTPException(status_code=409, detail=problem)
        if payload.cpu is not None and payload.memory is None:
            cpu, memory = normalize_fargate_resources(payload.cpu, None)
        else:
            cpu, memory = normalize_fargate_resources(
                payload.cpu if payload.cpu is not None else settings.deploy_default_cpu,
                payload.memory
                if payload.memory is not None
                else settings.deploy_default_memory,
            )
        resolved_port = payload.container_port or _project_container_port(project)
        health_check_path = payload.health_check_path or _project_health_path(project)
        autoscaling_enabled = (
            payload.autoscaling_enabled
            if payload.autoscaling_enabled is not None
            else True
        )
        min_tasks = payload.min_tasks if payload.min_tasks is not None else 1
        max_tasks = payload.max_tasks if payload.max_tasks is not None else 4
        if min_tasks > max_tasks:
            raise HTTPException(
                status_code=422,
                detail="min_tasks must be less than or equal to max_tasks",
            )
        deployment = database.create_deployment(
            project["id"],
            user["id"],
            account["id"],
            mode=requested_mode,
            region=account["region"],
            cpu=cpu,
            memory=memory,
            desired_count=payload.desired_count,
            container_port=resolved_port,
            health_check_path=health_check_path,
            env_vars_json=json.dumps(payload.env_vars, sort_keys=True),
            autoscaling_enabled=autoscaling_enabled,
            min_tasks=min_tasks,
            max_tasks=max_tasks,
        )
        database.log_audit(
            user["id"],
            "deployment.create",
            deployment["id"],
            request.client.host if request.client else None,
        )
        bundle = compile_terraform_bundle(
            project_name=project["name"],
            project_id=project["id"],
            deployment_id=deployment["id"],
            aws_region=account["region"],
            cpu=cpu,
            memory=memory,
            desired_count=payload.desired_count,
            container_port=resolved_port,
            health_check_path=health_check_path,
            environment=_project_environment(project),
            env_vars=payload.env_vars,
        )
        preflight = build_preflight_summary(
            bundle, starter_credit_usd=settings.deploy_starter_credits_usd
        )
        database.update_deployment(
            deployment["id"],
            plan_summary_json=json.dumps(
                {"mode": requested_mode, **preflight.as_dict()}, sort_keys=True
            ),
        )
        background_tasks.add_task(_execute_deployment, app, deployment["id"], user)
        refreshed = database.get_deployment(
            deployment["id"], user["id"], is_admin=True
        )
        return _deployment_out(refreshed or deployment)

    @app.get(
        "/api/projects/{project_id}/deployments",
        response_model=list[DeploymentOut],
    )
    def list_project_deployments(
        project_id: str, user: UserDep
    ) -> list[DeploymentOut]:
        _project_or_404(database, project_id, user)
        return [
            _deployment_out(row)
            for row in database.list_deployments(
                user["id"],
                project_id=project_id,
                is_admin=_is_admin(user),
            )
        ]

    @app.get("/api/deployments/{deployment_id}", response_model=DeploymentOut)
    def get_deployment(deployment_id: str, user: UserDep) -> DeploymentOut:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        return _deployment_out(row)

    def _autoscaling_out(row: dict[str, Any]) -> DeploymentAutoscalingOut:
        events = [
            DeploymentScalingEventOut(**event)
            for event in database.list_scaling_events(row["id"], limit=50)
        ]
        return DeploymentAutoscalingOut(
            deployment_id=row["id"],
            enabled=bool(row.get("autoscaling_enabled", 1)),
            min_tasks=int(row.get("min_tasks", 1)),
            max_tasks=int(row.get("max_tasks", 4)),
            interval_sec=settings.ecs_autoscaler_interval_sec,
            latest=events[0] if events else None,
            events=events,
        )

    @app.get(
        "/api/deployments/{deployment_id}/autoscaling",
        response_model=DeploymentAutoscalingOut,
    )
    def get_deployment_autoscaling(
        deployment_id: str, user: UserDep
    ) -> DeploymentAutoscalingOut:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        return _autoscaling_out(row)

    @app.patch(
        "/api/deployments/{deployment_id}/autoscaling",
        response_model=DeploymentAutoscalingOut,
    )
    def update_deployment_autoscaling(
        deployment_id: str,
        payload: DeploymentAutoscalingUpdate,
        user: UserDep,
        _: CsrfDep,
    ) -> DeploymentAutoscalingOut:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        min_tasks = (
            payload.min_tasks
            if payload.min_tasks is not None
            else int(row.get("min_tasks", 1))
        )
        max_tasks = (
            payload.max_tasks
            if payload.max_tasks is not None
            else int(row.get("max_tasks", 4))
        )
        if min_tasks > max_tasks:
            raise HTTPException(
                status_code=422,
                detail="min_tasks must be less than or equal to max_tasks",
            )
        database.update_deployment_autoscaling(
            deployment_id,
            enabled=payload.enabled,
            min_tasks=payload.min_tasks,
            max_tasks=payload.max_tasks,
        )
        updated = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        return _autoscaling_out(updated)

    @app.get("/api/deployments/{deployment_id}/files")
    def get_deployment_files(
        deployment_id: str, user: UserDep
    ) -> dict[str, Any]:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        project = database.get_project(
            row["project_id"], row["owner_id"], is_admin=True
        )
        account = database.get_aws_account(
            row["aws_account_id"], row["owner_id"]
        )
        if project is None or account is None:
            raise HTTPException(
                status_code=409, detail="Project or AWS account is unavailable"
            )
        bundle = compile_terraform_bundle(
            project_name=project["name"],
            project_id=project["id"],
            deployment_id=row["id"],
            aws_region=row["region"],
            cpu=row["cpu"],
            memory=row["memory"],
            desired_count=row["desired_count"],
            container_port=row["container_port"],
            health_check_path=row["health_check_path"],
            environment=_project_environment(project),
            env_vars=_deployment_env_vars(row),
        )
        return {
            "deployment_id": row["id"],
            "name_prefix": bundle.name_prefix,
            "files": bundle.files,
        }

    @app.post(
        "/api/deployments/{deployment_id}/destroy",
        response_model=DeploymentOut,
        status_code=202,
    )
    def destroy_deployment(
        deployment_id: str,
        background_tasks: BackgroundTasks,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> DeploymentOut:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        if row["mode"] != "live":
            raise HTTPException(
                status_code=409, detail="Only live deployments can be destroyed."
            )
        if row["status"] in {"destroying", "destroyed"}:
            raise HTTPException(
                status_code=409, detail="Deployment is already being destroyed."
            )
        if row["status"] not in {"live", "failed"}:
            raise HTTPException(
                status_code=409,
                detail="Deployment has no live resources to destroy.",
            )
        database.update_deployment(
            deployment_id,
            status="destroying",
            last_event="Teardown queued.",
            clear_error=True,
        )
        database.log_audit(
            user["id"],
            "deployment.destroy",
            deployment_id,
            request.client.host if request.client else None,
        )
        background_tasks.add_task(_destroy_deployment, app, deployment_id, user)
        updated = database.get_deployment(
            deployment_id, user["id"], is_admin=True
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        return _deployment_out(updated)

    @app.delete("/api/deployments/{deployment_id}")
    def delete_deployment_record(
        deployment_id: str,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> dict[str, str]:
        row = database.get_deployment(
            deployment_id, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Deployment not found")
        if row["status"] in {"applying", "destroying"} or _has_aws_resources(settings, row):
            raise HTTPException(
                status_code=409,
                detail="Tear down live AWS resources before deleting this record.",
            )
        if not database.delete_deployment(deployment_id, row["owner_id"]):
            raise HTTPException(status_code=404, detail="Deployment not found")
        database.log_audit(
            user["id"],
            "deployment.delete",
            deployment_id,
            request.client.host if request.client else None,
        )
        return {"status": "deleted"}

    @app.post("/api/projects", response_model=ProjectOut, status_code=201)
    def create_project(
        payload: ProjectCreate,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> ProjectOut:
        builtin_app = payload.builtin_app if payload.source_kind == "builtin" else None
        if payload.source_kind == "github":
            try:
                _, repo_name, canonical = validate_github_url(payload.repo_url or "")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        else:
            repo_name = f"CloudForge {builtin_app} benchmark"
            canonical = f"builtin://{builtin_app}"
        name = (payload.name or repo_name).strip()
        if not name or len(name) > 100 or any(ord(ch) < 0x20 for ch in name):
            raise HTTPException(status_code=422, detail="invalid project name")
        project = database.create_project(
            user["id"],
            name,
            canonical,
            builtin_app,
            "cloning",
            "{}",
            source_kind=payload.source_kind,
            builtin_app=builtin_app,
            network_policy_egress_json=json.dumps(
                [
                    rule.model_dump()
                    for rule in payload.network_policy_egress_allowlist
                ],
                sort_keys=True,
            ),
            iac_enabled=payload.iac_enabled,
            iac_config_json=json.dumps(
                {
                    "aws_region": payload.aws_region,
                    "environment": payload.environment,
                    "hostname": payload.hostname,
                    "oidc_role_arn": payload.oidc_role_arn,
                },
                sort_keys=True,
            ),
        )
        workspace = Path(settings.workspace_root) / project["id"]
        try:
            if payload.source_kind == "github":
                pat = payload.github_pat.get_secret_value() if payload.github_pat else None
                app.state.clone_repository(canonical, workspace, pat=pat)
            else:
                source = Path(settings.benchmark_root) / f"{builtin_app}_app"
                if not source.is_dir():
                    raise FileNotFoundError("built-in benchmark source unavailable")
                shutil.copytree(source, workspace)
            report = detect_repository(workspace)
            status = _status_from_report(report)
            database.update_project(
                project["id"],
                framework=report["framework"],
                status=status,
                compatibility_json=compatibility_json(report),
                support_tier=report.get("support_tier", "tier1_native"),
                support_diagnostics_json=json.dumps(report, sort_keys=True),
                stateless_confirmed=payload.stateless_confirmed,
                relaxed_security_context=payload.relaxed_security_context,
                port_override=payload.port_override,
                health_path_override=payload.health_path_override,
            )
        except Exception as exc:
            database.update_project(project["id"], status="clone_failed")
            database.log_audit(
                user["id"],
                "project.clone_failed",
                project["id"],
                request.client.host if request.client else None,
            )
            logger.warning("project clone failed", extra={"project_id": project["id"]})
            raise HTTPException(status_code=422, detail="repository clone failed") from exc
        database.log_audit(
            user["id"],
            "project.create",
            project["id"],
            request.client.host if request.client else None,
        )
        return _project_out(
            database.get_project(project["id"], user["id"], is_admin=True)  # type: ignore[arg-type]
        )

    @app.patch("/api/projects/{project_id}", response_model=ProjectOut)
    def update_project_settings(
        project_id: str,
        payload: ProjectUpdate,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> ProjectOut:
        project = _project_or_404(database, project_id, user)
        try:
            iac_config = json.loads(project.get("iac_config_json") or "{}")
        except json.JSONDecodeError:
            iac_config = {}
        iac_changes = {
            key: value
            for key, value in {
                "aws_region": payload.aws_region,
                "environment": payload.environment,
                "hostname": payload.hostname,
                "oidc_role_arn": payload.oidc_role_arn,
            }.items()
            if value is not None
            or (key in {"hostname", "oidc_role_arn"} and key in payload.model_fields_set)
        }
        service: dict[str, Any] = {}
        if payload.service_path is not None:
            workspace = Path(settings.workspace_root) / project_id
            if not workspace.is_dir():
                raise HTTPException(
                    status_code=409,
                    detail="The repository copy is missing. Add the project again.",
                )
            try:
                report = detect_repository(workspace, payload.service_path)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            service = {
                "status": _status_from_report(report),
                "framework": report["framework"],
                "compatibility_json": compatibility_json(report),
                "support_tier": report.get("support_tier", "tier1_native"),
                "support_diagnostics_json": json.dumps(report, sort_keys=True),
            }
        iac_config.update(iac_changes)
        database.update_project(
            project_id,
            stateless_confirmed=payload.stateless_confirmed,
            relaxed_security_context=payload.relaxed_security_context,
            port_override=payload.port_override,
            health_path_override=payload.health_path_override,
            clear_port_override="port_override" in payload.model_fields_set
            and payload.port_override is None,
            clear_health_path_override="health_path_override" in payload.model_fields_set
            and payload.health_path_override is None,
            network_policy_egress_json=(
                json.dumps(
                    [
                        rule.model_dump()
                        for rule in payload.network_policy_egress_allowlist
                    ],
                    sort_keys=True,
                )
                if payload.network_policy_egress_allowlist is not None
                else None
            ),
            **service,
            iac_enabled=payload.iac_enabled,
            iac_config_json=json.dumps(iac_config, sort_keys=True) if iac_changes else None,
        )
        database.log_audit(
            user["id"],
            "project.update",
            project_id,
            request.client.host if request.client else None,
        )
        return _project_out(
            database.get_project(project_id, user["id"], is_admin=True)  # type: ignore[arg-type]
        )

    @app.delete("/api/projects/{project_id}")
    def delete_project(
        project_id: str,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> dict[str, str]:
        project = _project_or_404(database, project_id, user)
        deployments = database.list_deployments(
            project["owner_id"], project_id=project_id, is_admin=True, limit=-1
        )
        # A failed live deployment can still own resources, and its Terraform
        # state goes with the project, so it has to be settled first.
        if any(
            row["status"] not in {"planned", "failed"}
            if row["mode"] == "dry_run"
            else row["status"] != "destroyed"
            for row in deployments
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "This project still has a live or running deployment. Tear it "
                    "down, or delete its record, before deleting the project."
                ),
            )
        runs = database.list_project_runs(
            project_id, project["owner_id"], is_admin=True, limit=-1
        )
        # A run orphaned by a server restart keeps its status forever, so an old
        # one doesn't block the delete.
        cutoff = datetime.now(UTC) - _STALE_RUN_AGE
        if any(
            run["status"] in {"queued", "running"}
            and datetime.fromisoformat(run["updated_at"]) > cutoff
            for run in runs
        ):
            raise HTTPException(
                status_code=409,
                detail="Wait for the current pipeline run to finish first.",
            )
        if not database.delete_project(project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        for folder in (
            Path(settings.workspace_root) / project_id,
            *(Path(settings.deploy_workspace_root) / row["id"] for row in deployments),
        ):
            shutil.rmtree(folder, ignore_errors=True)
            if folder.exists():
                logger.warning(
                    "project files were not fully removed", extra={"folder": str(folder)}
                )
        database.log_audit(
            user["id"],
            "project.delete",
            project_id,
            request.client.host if request.client else None,
        )
        return {"status": "deleted"}

    @app.get("/api/projects", response_model=list[ProjectOut])
    def list_projects(user: UserDep) -> list[ProjectOut]:
        return [
            _project_out(row)
            for row in database.list_projects(user["id"], is_admin=_is_admin(user))
        ]

    @app.get("/api/projects/{project_id}", response_model=ProjectOut)
    def get_project(
        project_id: str, user: UserDep
    ) -> ProjectOut:
        return _project_out(_project_or_404(database, project_id, user))

    @app.get("/api/projects/{project_id}/runs", response_model=list[RunOut])
    def list_project_runs(
        project_id: str, user: UserDep
    ) -> list[RunOut]:
        _project_or_404(database, project_id, user)
        return [
            _run_out(run)
            for run in database.list_project_runs(
                project_id, user["id"], is_admin=_is_admin(user)
            )
        ]

    @app.post("/api/projects/{project_id}/runs", response_model=RunOut, status_code=202)
    def start_run(
        project_id: str,
        background_tasks: BackgroundTasks,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> RunOut:
        project = _project_or_404(database, project_id, user)
        try:
            diagnostics = json.loads(project.get("support_diagnostics_json") or "{}")
        except json.JSONDecodeError:
            diagnostics = {}
        diagnostic_code = diagnostics.get("diagnostic_code", project["status"])
        support_tier = project.get("support_tier", "tier1_native")
        if diagnostic_code == "requires_selection":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "requires_selection",
                    "support_tier": support_tier,
                    "message": diagnostics.get(
                        "diagnostic_message",
                        "Multiple supported applications were detected; select one.",
                    ),
                    "candidates": diagnostics.get("candidates", []),
                    "next_step": "select_candidate",
                },
            )
        if diagnostic_code in {"requires_builder_or_dockerfile", "unsupported"}:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": diagnostic_code,
                    "support_tier": support_tier,
                    "message": diagnostics.get(
                        "diagnostic_message",
                        "This repository needs a Dockerfile or the Sprint 11C universal builder.",
                    ),
                    "detected": diagnostics,
                    "next_step": "add_dockerfile_or_wait_for_sprint_11c",
                },
            )
        if diagnostic_code == "blocked_unsafe":
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "blocked_unsafe",
                    "support_tier": support_tier,
                    "message": diagnostics.get(
                        "diagnostic_message",
                        "The Dockerfile violates the BYOD hard-block policy.",
                    ),
                    "blocked_reasons": diagnostics.get("blocked_reasons", []),
                },
            )
        if project["status"] != "ready":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": project["status"],
                    "support_tier": support_tier,
                    "message": "Project is not ready for a run.",
                },
            )
        stale_source = False
        if project.get("source_kind") == "github":
            workspace = Path(settings.workspace_root) / project["id"]
            try:
                if workspace.exists():
                    app.state.refresh_repository(project["repo_url"], workspace)
                else:
                    app.state.clone_repository(project["repo_url"], workspace)
            except Exception as exc:
                logger.warning(
                    "project workspace refresh failed for %s (%s)",
                    project["id"],
                    type(exc).__name__,
                )
                # Access tokens aren't stored, so a private repository can't be
                # fetched again. The imported copy still runs.
                stale_source = workspace.is_dir() and "could not read Username" in str(exc)
                if not stale_source:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Repository refresh failed: {exc}",
                    ) from exc
        if support_tier == "tier3_phase1_only":
            execution_mode = "phase1_only"
            metric_source = "not_measured"
        elif settings.runner_mode == "real":
            execution_mode = "stage3a_docker_cgroups"
            metric_source = "live_k6_prometheus_cgroup"
        elif diagnostics.get("build_strategy") in {"byod", "paketo"}:
            execution_mode = "phase1_validation_only"
            metric_source = "not_measured"
        else:
            execution_mode = "calibrated_simulation"
            metric_source = "simulated_samples"
        run = database.create_run(
            project_id,
            user["id"],
            execution_mode=execution_mode,
            metric_source=metric_source,
            support_tier=support_tier,
            diagnostic_code=diagnostic_code,
        )
        database.add_pipeline_event(
            run["id"],
            user["id"],
            "queued",
            "started",
            "Pipeline queued.",
            execution_mode,
            metric_source,
        )
        if stale_source:
            database.add_pipeline_event(
                run["id"],
                user["id"],
                "source",
                "warning",
                "This repository is private, so the run uses the copy from when the project "
                "was imported. Import it again to pick up newer commits.",
                execution_mode,
                metric_source,
            )
        database.log_audit(
            user["id"], "run.start", run["id"], request.client.host if request.client else None
        )
        background_tasks.add_task(_execute_run, app, run["id"], project, user)
        return _run_out(run)

    @app.get("/api/runs/{run_id}", response_model=RunOut)
    def get_run(
        run_id: str, user: UserDep, _: RunPollRateLimitDep
    ) -> RunOut:
        return _run_out(_run_or_404(database, run_id, user))

    @app.get(
        "/api/runs/{run_id}/intelligence", response_model=RouteIntelligenceOut
    )
    def get_route_intelligence(
        run_id: str, user: UserDep
    ) -> RouteIntelligenceOut:
        run = _run_or_404(database, run_id, user)
        report = database.get_route_report(
            run_id, user["id"], is_admin=_is_admin(user)
        )
        if report is None:
            raise HTTPException(
                status_code=404, detail="Route intelligence was not emitted for this run"
            )
        return RouteIntelligenceOut(
            run_id=run_id,
            execution_mode=run["execution_mode"],
            metric_source=run["metric_source"],
            routes=report["routes"],
            calibration=report["calibration"],
            phase1_fallback=bool(run.get("phase1_fallback", 0)),
            startup_diagnostic=run.get("startup_diagnostic"),
        )

    @app.get("/api/runs/{run_id}/events")
    def run_events(
        run_id: str,
        request: Request,
        user: UserDep,
    ) -> StreamingResponse:
        _run_or_404(database, run_id, user)
        try:
            cursor = max(0, int(request.headers.get("last-event-id", "0")))
        except ValueError:
            cursor = 0

        async def events():
            nonlocal cursor
            heartbeat = 0
            while True:
                pending = database.list_pipeline_events(
                    run_id,
                    user["id"],
                    after_event_id=cursor,
                    is_admin=_is_admin(user),
                    limit=100,
                )
                for event in pending:
                    cursor = int(event["event_id"])
                    data = {
                        "event_id": cursor,
                        "run_id": event["run_id"],
                        "stage": event["stage"],
                        "status": event["status"],
                        "detail": event["detail"],
                        "execution_mode": event["execution_mode"],
                        "metric_source": event["metric_source"],
                        "created_at": event["created_at"],
                    }
                    yield f"id: {cursor}\nevent: progress\ndata: {json.dumps(data)}\n\n"
                run = _run_or_404(database, run_id, user)
                if run["status"] in {"completed", "failed"} and not pending:
                    yield "event: done\ndata: {}\n\n"
                    break
                if not pending:
                    heartbeat += 1
                    if heartbeat % 10 == 0:
                        yield ": keepalive\n\n"
                    await asyncio.sleep(0.5)

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/runs/{run_id}/artifacts", response_model=list[ArtifactOut])
    def list_artifacts(
        run_id: str, user: UserDep
    ) -> list[ArtifactOut]:
        _run_or_404(database, run_id, user)
        return [
            _artifact_out(row)
            for row in database.list_artifacts(
                run_id, user["id"], is_admin=_is_admin(user)
            )
        ]

    @app.get("/api/artifacts/{artifact_id}", response_model=ArtifactOut)
    def get_artifact(
        artifact_id: str, user: UserDep
    ) -> ArtifactOut:
        row = database.get_artifact(artifact_id, user["id"], is_admin=_is_admin(user))
        if row is None:
            raise HTTPException(status_code=404, detail="Artifact not found")
        return _artifact_out(row)

    @app.post("/api/runs/{run_id}/pr", response_model=PRCreateOut)
    def create_pr(
        run_id: str,
        payload: PRCreateRequest,
        request: Request,
        user: UserDep,
        _: CsrfDep,
        __: PrRateLimitDep,
    ) -> PRCreateOut:
        run = _run_or_404(database, run_id, user)
        project = _project_or_404(database, run["project_id"], user)
        pat = payload.github_pat.get_secret_value()
        artifacts = database.list_artifacts(
            run_id, user["id"], is_admin=_is_admin(user)
        )
        files = _run_pr_files(project, artifacts, include_iac=payload.include_iac)
        if not files:
            raise HTTPException(
                status_code=409, detail="This run produced no files to put in a pull request."
            )
        body_parts = [payload.body.strip()] if payload.body.strip() else []
        if payload.include_iac:
            iac_paths = sorted(
                artifact["path"]
                for artifact in artifacts
                if artifact.get("path")
            )
            if iac_paths:
                try:
                    iac_config = json.loads(project.get("iac_config_json") or "{}")
                except json.JSONDecodeError:
                    iac_config = {}
                environment = payload.environment or iac_config.get("environment", "prod")
                body_parts.append("## CloudForge generated IaC/Helm bundle")
                body_parts.append(f"Environment: `{environment}`")
                body_parts.append(
                    "Files:\n" + "\n".join(f"- `{path}`" for path in iac_paths[:80])
                )
            validation = next(
                (
                    artifact["content"]
                    for artifact in artifacts
                    if artifact["name"] == "iac-validation.json"
                ),
                None,
            )
            if validation:
                body_parts.append("## Static IaC validation")
                body_parts.append(
                    "```json\n" + validation[:4000] + "\n```"
                )
            body_parts.append(
                "Merging `.github/workflows/cd.yml` makes later pushes run `terraform apply` "
                "once the AWS variables it names are set in this repository. That creates "
                "billable AWS resources, so remove the file if you don't want it."
            )
            body_parts.append(
                "Static validation only: this PR does not claim a live AWS deployment "
                "or a live 1M-RPS load test."
            )
        pr_body = "\n\n".join(body_parts)[:10000]
        try:
            pr_url = app.state.pr_service.create_pull_request(
                project["repo_url"],
                pat,
                title=payload.title,
                body=pr_body,
                head_branch=_pr_branch(run_id),
                files=files,
            )
        except GitHubPRError as exc:
            logger.warning(
                "GitHub pull request failed for run %s: %s", run_id, str(exc)[:400]
            )
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except Exception as exc:
            logger.warning(
                "GitHub pull request failed for run %s (%s)",
                run_id,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    "GitHub pull request failed "
                    f"({type(exc).__name__}). Check the PAT permissions and repository URL."
                ),
            ) from exc
        database.log_audit(
            user["id"], "run.pr", run_id, request.client.host if request.client else None
        )
        # Read the branch back, so "created" means the files are really there.
        record = app.state.pr_service.check_pull_request(
            project["repo_url"], head_branch=_pr_branch(run_id), files=files, url=pr_url, pat=pat
        )
        database.set_run_pull_request(run_id, record)
        return PRCreateOut(pr_url=pr_url, pull_request=PullRequestOut(**record))

    @app.get("/api/runs/{run_id}/pr", response_model=PullRequestOut)
    def pull_request_status(
        run_id: str, user: UserDep, refresh: bool = Query(default=False)
    ) -> PullRequestOut:
        """Where this run's pull request stands. GitHub allows 60 of these an hour."""

        run = _run_or_404(database, run_id, user)
        known = _pull_request_out(run)
        if known is not None:
            settled = known.state == "merged" and not known.missing
            wait = 10 if refresh else 300
            if (settled and not refresh) or _seconds_since(known.checked_at) < wait:
                return known
        project = _project_or_404(database, run["project_id"], user)
        artifacts = database.list_artifacts(run_id, user["id"], is_admin=_is_admin(user))
        record = app.state.pr_service.check_pull_request(
            project["repo_url"],
            head_branch=_pr_branch(run_id),
            files=_run_pr_files(project, artifacts, include_iac=True),
            url=known.url if known else None,
        )
        if record["state"] == "unknown" and known is not None and known.url:
            # Keep the last real answer when GitHub can't be read right now.
            record = {**known.model_dump(), "note": record["note"],
                      "checked_at": record["checked_at"]}
        database.set_run_pull_request(run_id, record)
        return PullRequestOut(**record)

    @app.post("/api/chat/sessions", response_model=ChatSessionOut, status_code=201)
    def create_chat_session(
        payload: ChatSessionCreate,
        user: UserDep,
        _: CsrfDep,
    ) -> ChatSessionOut:
        project = _project_or_404(database, payload.project_id, user)
        provider = getattr(app.state.chat_provider, "name", "fallback")
        session = database.create_chat_session(project["id"], user["id"], provider)
        return ChatSessionOut(
            id=session["id"],
            project_id=session["project_id"],
            provider=session["provider"],
            created_at=session["created_at"],
        )

    @app.post("/api/chat/sessions/{session_id}/messages", response_model=ChatReplyOut)
    def chat_message(
        session_id: str,
        payload: ChatMessageRequest,
        user: UserDep,
        _: CsrfDep,
    ) -> ChatReplyOut:
        session = database.get_chat_session(
            session_id, user["id"], is_admin=_is_admin(user)
        )
        if session is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
        project = _project_or_404(database, session["project_id"], user)
        try:
            message = validate_message(payload.message, settings.max_message_length)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        ui_context: dict[str, str] = {}
        if payload.ui_context is not None:
            try:
                page = validate_ui_page(payload.ui_context.page)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            ui_context["page"] = page
            if payload.ui_context.project_id:
                context_project = _project_or_404(
                    database, payload.ui_context.project_id, user
                )
                if context_project["id"] != project["id"]:
                    raise HTTPException(status_code=404, detail="Project not found")
                ui_context["project_id"] = context_project["id"]
            if payload.ui_context.run_id:
                context_run = _run_or_404(database, payload.ui_context.run_id, user)
                if context_run["project_id"] != project["id"]:
                    raise HTTPException(status_code=404, detail="Pipeline run not found")
                ui_context["run_id"] = context_run["id"]
        database.add_chat_message(session_id, user["id"], "user", message)
        context = _chat_context(
            database, project, user, research_ui=settings.research_ui
        )
        context["ui_context"] = ui_context
        reply = app.state.chat_provider.reply(message, context)
        reply = reply.model_copy(
            update={
                "deep_links": [
                    link for link in reply.deep_links if is_safe_deep_link(link)
                ]
            }
        )
        database.add_chat_message(session_id, user["id"], "assistant", reply.reply)
        return reply

    @app.get("/api/chat/sessions/{session_id}", response_model=ChatSessionOut)
    def get_chat_session(
        session_id: str, user: UserDep
    ) -> ChatSessionOut:
        session = database.get_chat_session(
            session_id, user["id"], is_admin=_is_admin(user)
        )
        if session is None:
            raise HTTPException(status_code=404, detail="Chat session not found")
        messages = database.list_chat_messages(
            session_id, user["id"], is_admin=_is_admin(user)
        )
        return ChatSessionOut(
            id=session["id"],
            project_id=session["project_id"],
            provider=session["provider"],
            created_at=session["created_at"],
            messages=messages,
        )

    @app.get("/api/admin/overview")
    def admin_overview(admin: AdminDep, _: AdminRateLimitDep) -> dict[str, int]:
        return database.admin_overview()

    @app.get("/api/admin/users")
    def admin_users(user: AdminDep, _: AdminRateLimitDep) -> list[dict[str, Any]]:
        return database.list_users()

    @app.patch("/api/admin/users/{user_id}")
    def admin_update_user(
        user_id: str,
        payload: AdminUserUpdate,
        request: Request,
        admin: AdminDep,
        _: CsrfDep,
        __: AdminRateLimitDep,
    ) -> dict[str, str]:
        target = database.get_user_by_id(user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if payload.role is not None:
            if target["role"] == "admin" and payload.role != "admin":
                if database.count_active_admins() <= 1:
                    raise HTTPException(status_code=409, detail="Cannot remove the last admin")
            database.update_user_role(user_id, payload.role)
        active_change = payload.is_active
        if active_change is None and payload.disabled is not None:
            active_change = not payload.disabled
        if active_change is not None:
            if not active_change and target["id"] == admin["id"]:
                raise HTTPException(
                    status_code=409, detail="Cannot deactivate your own account"
                )
            if target["role"] == "admin" and not active_change:
                if database.count_active_admins() <= 1:
                    raise HTTPException(status_code=409, detail="Cannot disable the last admin")
            database.set_user_active(user_id, active_change)
            if not active_change:
                # Suspending a user must also kill access JWTs already in flight.
                database.bump_token_version(user_id)
                database.revoke_all_refresh_tokens(user_id)
        database.log_audit(
            admin["id"],
            "admin.user_update",
            user_id,
            request.client.host if request.client else None,
        )
        return {"status": "updated"}

    @app.get("/api/admin/projects")
    def admin_projects(admin: AdminDep, _: AdminRateLimitDep) -> list[dict[str, Any]]:
        return database.list_admin_projects()

    @app.get("/api/admin/runs")
    def admin_runs(admin: AdminDep, _: AdminRateLimitDep) -> list[dict[str, Any]]:
        return database.list_admin_runs()

    @app.get("/api/admin/deployments")
    def admin_deployments(
        admin: AdminDep, _: AdminRateLimitDep
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for row in database.list_admin_deployments():
            item = _deployment_out(row).model_dump()
            item["project_name"] = row.get("project_name")
            item["owner_username"] = row.get("owner_username")
            rows.append(item)
        return rows

    @app.get("/api/admin/audit")
    def admin_audit(admin: AdminDep, _: AdminRateLimitDep) -> list[dict[str, Any]]:
        return database.list_audit()

    if settings.research_ui:
        # The single composition point between the production core and the
        # research layer. Imported lazily so the research package is never
        # loaded when the toggle is off.
        from cloudforge.control_plane.research_routes import create_research_router

        app.include_router(create_research_router(settings, database))

    return app
