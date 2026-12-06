"""FastAPI control plane for Sprint 9: auth, projects, pipeline, chat, evidence."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import shutil
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from cloudforge.control_plane.chat import ChatProvider, build_provider
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.models import (
    AdminUserUpdate,
    ArtifactOut,
    ChatMessageRequest,
    ChatReplyOut,
    ChatSessionCreate,
    ChatSessionOut,
    GateEvidenceOut,
    GateSummaryOut,
    LoginRequest,
    PRCreateOut,
    PRCreateRequest,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    RegisterRequest,
    RouteIntelligenceOut,
    RunnerEventIn,
    RunOut,
    SimulationOut,
    SimulationRequest,
    UserOut,
)
from cloudforge.control_plane.runner import (
    HttpRunnerClient,
    RunnerRequest,
    RunnerResult,
    sha256_text,
)
from cloudforge.control_plane.security import (
    BodySizeLimitMiddleware,
    RateLimiter,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    clear_auth_cookies,
    create_session_tokens,
    dummy_verify,
    hash_password,
    hash_token,
    is_safe_deep_link,
    require_admin,
    require_csrf,
    require_user,
    set_auth_cookies,
    validate_gate,
    validate_github_url,
    validate_message,
    validate_password,
    validate_ui_page,
    validate_username,
    verify_password,
)
from cloudforge.control_plane.services import (
    GitHubPRService,
    clone_repository,
    compatibility_json,
    detect_repository,
)
from cloudforge.control_plane.settings import Settings
from cloudforge.control_plane.simulations import simulate_holt_series

logger = logging.getLogger("cloudforge.control_plane")

UserDep = Annotated[dict[str, Any], Depends(require_user)]
AdminDep = Annotated[dict[str, Any], Depends(require_admin)]
CsrfDep = Annotated[None, Depends(require_csrf)]


def _user_out(user: dict[str, Any]) -> UserOut:
    return UserOut(id=user["id"], username=user["username"], role=user["role"])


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
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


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
        content=row["content"],
        sha256=row["sha256"],
        media_type=row["media_type"],
        created_at=row["created_at"],
        validator_status=validator_status,
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _official_gate_summary(settings: Settings) -> GateSummaryOut:
    root = Path(settings.evidence_root)
    evidence_hashes: dict[str, str] = {}
    gate_a_path = root / "sprint1" / "LATEST.json"
    latest = _load_json(gate_a_path)
    active = latest.get("active") if latest else None
    gate_a = None
    if isinstance(active, dict):
        fallback = active.get("fallback") or {}
        gate_a = {
            "status": active.get("status", "unknown"),
            "attempt_id": active.get("attempt_id", "unknown"),
            "valid": bool(active.get("valid", False)),
            "passed": bool(active.get("passed", False)),
            "rho_cpu": active.get("rho_cpu", 0.0),
            "p_value_cpu": active.get("p_value_cpu", 1.0),
            "fallback": {
                "cpu": bool(fallback.get("cpu", False)),
                "memory": bool(fallback.get("memory", False)),
            },
        }
        evidence_hashes["gate_a"] = _file_sha256(gate_a_path)

    gate_b_run = root / "gate_b" / "run.json"
    gate_b_probe = root / "gate_b" / "probe_results.json"
    gate_b_scale = root / "gate_b" / "scale_event.json"
    gate_b_boot = root / "gate_b" / "boot_measurement.json"
    run_data = _load_json(gate_b_run)
    probe_data = _load_json(gate_b_probe)
    scale_data = _load_json(gate_b_scale)
    boot_data = _load_json(gate_b_boot)
    gate_b = None
    if run_data or probe_data:
        probe_data = probe_data or {}
        checks: dict[str, bool] = {
            "health": bool(probe_data.get("health", {}).get("ok")),
            "metrics": bool(probe_data.get("metrics", {}).get("ok")),
            "cloud_metadata_denied": bool(
                probe_data.get("metadata", {}).get("denied")
            ),
            "public_egress_denied": bool(probe_data.get("public", {}).get("denied")),
            "ipv6_link_local_denied": bool(
                probe_data.get("ipv6_link_local", {}).get("denied")
            ),
        }
        burst = probe_data.get("burst", {})
        checks["admission_429"] = int(burst.get("shed", 0)) > 0
        checks["controller_scaled"] = bool(
            (scale_data or {}).get("scale_events")
        )
        checks["boot_ewma"] = bool((boot_data or {}).get("controller"))
        gate_b = {
            "passed": bool(checks) and all(checks.values()),
            "cluster": str((run_data or {}).get("cluster", "cloudforge-gateb")),
            "checks": checks,
        }
        if gate_b_run.exists():
            evidence_hashes["gate_b_run"] = _file_sha256(gate_b_run)
        if gate_b_probe.exists():
            evidence_hashes["gate_b_probes"] = _file_sha256(gate_b_probe)
        if gate_b_scale.exists():
            evidence_hashes["gate_b_scale"] = _file_sha256(gate_b_scale)
        if gate_b_boot.exists():
            evidence_hashes["gate_b_boot"] = _file_sha256(gate_b_boot)

    gate_c_path = root / "gate_c" / "full_480" / "statistical_summary.json"
    gate_c_data = _load_json(gate_c_path)
    gate_c = None
    if gate_c_data:
        gate_c = {
            "total_runs": int(gate_c_data.get("total_runs", 0)),
            "execution_mode": (gate_c_data.get("execution_modes") or ["unknown"])[0],
            "metric_source": (gate_c_data.get("metric_sources") or ["unknown"])[0],
            "pareto": gate_c_data.get("pareto", []),
            "per_cell": gate_c_data.get("per_cell", []),
        }
        evidence_hashes["gate_c_full_480"] = _file_sha256(gate_c_path)

    return GateSummaryOut(
        gate_a=gate_a,
        gate_b=gate_b,
        gate_c=gate_c,
        evidence_hashes=evidence_hashes,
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
    db: Database, project: dict[str, Any], user: dict[str, Any]
) -> dict[str, Any]:
    runs = db.list_runs(user["id"], is_admin=_is_admin(user), limit=20)
    project_runs = [run for run in runs if run["project_id"] == project["id"]]
    latest = project_runs[0] if project_runs else None
    try:
        compatibility = json.loads(project.get("compatibility_json") or "{}")
    except json.JSONDecodeError:
        compatibility = {}
    return {
        "project_id": project["id"],
        "project_name": project["name"],
        "framework": project["framework"],
        "project_status": project["status"],
        "run_id": latest["id"] if latest else None,
        "run_status": latest["status"] if latest else None,
        "compatibility": compatibility,
        "gate_summary": _gate_summary(db, project["id"], user),
    }


def _execute_run(
    app: FastAPI,
    run_id: str,
    project: dict[str, Any],
    user: dict[str, Any],
) -> None:
    db: Database = app.state.db
    settings: Settings = app.state.settings
    db.update_run(run_id, status="running", stage="analyzing")
    repo_path = Path(settings.workspace_root) / project["id"]
    try:
        diagnostics = json.loads(project.get("support_diagnostics_json") or "{}")
    except json.JSONDecodeError:
        diagnostics = {}
    support_tier = project.get("support_tier", "tier1_native")
    if support_tier == "tier3_phase1_only":
        framework = "spa"
    elif support_tier == "tier2_universal":
        framework = "byod"
    else:
        framework = project["framework"] or "fastapi"
    request = RunnerRequest(
        run_id=run_id,
        project_id=project["id"],
        owner_id=user["id"],
        repo_path=str(repo_path),
        repo_url=project["repo_url"],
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
                else "Pipeline failed."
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
    except Exception:
        error_id = str(uuid.uuid4())
        logger.exception("pipeline run failed", extra={"error_id": error_id, "run_id": run_id})
        db.update_run(run_id, status="failed", stage="failed", error_id=error_id)
        failed_run = db.get_run(run_id, user["id"], is_admin=True)
        if failed_run is not None:
            db.add_pipeline_event(
                run_id,
                user["id"],
                "failed",
                "failed",
                "Pipeline failed. Use the error ID when requesting support.",
                failed_run["execution_mode"],
                failed_run["metric_source"],
            )


def create_app(
    settings: Settings | None = None,
    *,
    db: Database | None = None,
    runner_client: Any | None = None,
    chat_provider: ChatProvider | None = None,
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
    app.state.clone_repository = clone_repository
    app.state.pr_service = GitHubPRService()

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
    def register(payload: RegisterRequest, request: Request) -> UserOut:
        username = validate_username(payload.username)
        password = validate_password(payload.password)
        if database.get_user_by_username(username) is not None:
            raise HTTPException(status_code=409, detail="Username already exists")
        user = database.create_user(username, hash_password(password), "user")
        database.log_audit(
            user["id"], "user.register", username, request.client.host if request.client else None
        )
        return _user_out(user)

    @app.post("/api/auth/login", response_model=UserOut)
    def login(payload: LoginRequest, response: Response, request: Request) -> UserOut:
        user = database.get_user_by_username(validate_username(payload.username))
        if user is None:
            dummy_verify(payload.password)
            raise HTTPException(status_code=401, detail="Invalid credentials")
        if user["disabled"] or not verify_password(user["password_hash"], payload.password):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        access, refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, refresh, csrf, settings)
        database.log_audit(
            user["id"],
            "user.login",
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
        from datetime import datetime

        if datetime.fromisoformat(row["expires_at"]) <= datetime.now().astimezone():
            raise HTTPException(status_code=401, detail="Refresh token expired")
        user = database.get_user_by_id(row["user_id"])
        if user is None or user["disabled"]:
            raise HTTPException(status_code=401, detail="User is disabled")
        database.revoke_refresh_token(row["token_hash"])
        access, new_refresh, csrf = create_session_tokens(database, user, settings)
        set_auth_cookies(response, access, new_refresh, csrf, settings)
        return _user_out(user)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, str]:
        token = request.cookies.get(settings.refresh_token_cookie)
        if token:
            database.revoke_refresh_token(hash_token(token))
        clear_auth_cookies(response, settings)
        return {"status": "logged_out"}

    @app.get("/api/auth/me", response_model=UserOut)
    def me(user: UserDep) -> UserOut:
        return _user_out(user)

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
            diagnostic_code = report.get("diagnostic_code", "unsupported")
            if diagnostic_code == "blocked_unsafe":
                status = "blocked_unsafe"
            elif diagnostic_code == "requires_builder_or_dockerfile":
                status = "requires_builder_or_dockerfile"
            elif diagnostic_code == "unsupported":
                status = "unsupported"
            else:
                status = "ready"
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
        _project_or_404(database, project_id, user)
        database.update_project(
            project_id,
            stateless_confirmed=payload.stateless_confirmed,
            relaxed_security_context=payload.relaxed_security_context,
            port_override=payload.port_override,
            health_path_override=payload.health_path_override,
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
        if support_tier == "tier3_phase1_only":
            execution_mode = "phase1_only"
            metric_source = "not_measured"
        elif support_tier == "tier2_universal":
            execution_mode = "phase1_validation_only"
            metric_source = "not_measured"
        elif settings.runner_mode == "real":
            execution_mode = "stage3a_docker_cgroups"
            metric_source = "live_k6_prometheus_cgroup"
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
        database.log_audit(
            user["id"], "run.start", run["id"], request.client.host if request.client else None
        )
        background_tasks.add_task(_execute_run, app, run["id"], project, user)
        return _run_out(run)

    @app.get("/api/runs/{run_id}", response_model=RunOut)
    def get_run(run_id: str, user: UserDep) -> RunOut:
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
    ) -> PRCreateOut:
        run = _run_or_404(database, run_id, user)
        project = _project_or_404(database, run["project_id"], user)
        pat = payload.github_pat.get_secret_value()
        try:
            pr_url = app.state.pr_service.create_pull_request(
                project["repo_url"],
                pat,
                title=payload.title,
                body=payload.body,
                head_branch=f"cloudforge/run-{run_id[:8]}",
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail="GitHub pull request failed") from exc
        database.log_audit(
            user["id"], "run.pr", run_id, request.client.host if request.client else None
        )
        return PRCreateOut(pr_url=pr_url)

    @app.get("/api/projects/{project_id}/gates/{gate}", response_model=GateEvidenceOut)
    def get_gate(
        project_id: str, gate: str, user: UserDep
    ) -> GateEvidenceOut:
        _project_or_404(database, project_id, user)
        try:
            normalized = validate_gate(gate)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        row = database.get_gate_evidence(
            project_id, normalized, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Gate evidence not found")
        return GateEvidenceOut(
            gate=row["gate"],
            content=row["content"],
            sha256=row["sha256"],
            execution_mode=row["execution_mode"],
            metric_source=row["metric_source"],
            created_at=row["created_at"],
        )

    @app.get("/api/gates/summary", response_model=GateSummaryOut)
    def gate_summary(user: UserDep) -> GateSummaryOut:
        # Official, read-only gate evidence is visible to authenticated users.
        return _official_gate_summary(settings)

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
        context = _chat_context(database, project, user)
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

    @app.post("/api/simulations/holt", response_model=SimulationOut)
    def simulate(
        payload: SimulationRequest,
        user: UserDep,
        _: CsrfDep,
    ) -> SimulationOut:
        try:
            return simulate_holt_series(settings, payload)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=503, detail="Gate C calibration artifacts unavailable"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/admin/users")
    def admin_users(user: AdminDep) -> list[dict[str, Any]]:
        return database.list_users()

    @app.patch("/api/admin/users/{user_id}")
    def admin_update_user(
        user_id: str,
        payload: AdminUserUpdate,
        request: Request,
        admin: AdminDep,
        _: CsrfDep,
    ) -> dict[str, str]:
        target = database.get_user_by_id(user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if payload.role is not None:
            if target["role"] == "admin" and payload.role != "admin":
                if database.count_active_admins() <= 1:
                    raise HTTPException(status_code=409, detail="Cannot remove the last admin")
            database.update_user_role(user_id, payload.role)
        if payload.disabled is not None:
            if target["role"] == "admin" and payload.disabled:
                if database.count_active_admins() <= 1:
                    raise HTTPException(status_code=409, detail="Cannot disable the last admin")
            database.set_user_disabled(user_id, payload.disabled)
        database.log_audit(
            admin["id"],
            "admin.user_update",
            user_id,
            request.client.host if request.client else None,
        )
        return {"status": "updated"}

    @app.get("/api/admin/runs")
    def admin_runs(admin: AdminDep) -> list[dict[str, Any]]:
        return database.list_runs(admin["id"], is_admin=True)

    @app.get("/api/admin/audit")
    def admin_audit(admin: AdminDep) -> list[dict[str, Any]]:
        return database.list_audit()

    return app
