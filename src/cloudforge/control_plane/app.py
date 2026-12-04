"""FastAPI control plane for Sprint 9: auth, projects, pipeline, chat, evidence."""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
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
    LoginRequest,
    PRCreateOut,
    PRCreateRequest,
    ProjectCreate,
    ProjectOut,
    RegisterRequest,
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
    require_admin,
    require_csrf,
    require_user,
    set_auth_cookies,
    validate_gate,
    validate_github_url,
    validate_message,
    validate_password,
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
    return ProjectOut(
        id=row["id"],
        name=row["name"],
        repo_url=row["repo_url"],
        framework=row["framework"],
        status=row["status"],
        compatibility=compatibility,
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
        error_id=row["error_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _artifact_out(row: dict[str, Any]) -> ArtifactOut:
    return ArtifactOut(
        id=row["id"],
        run_id=row["run_id"],
        name=row["name"],
        content=row["content"],
        sha256=row["sha256"],
        media_type=row["media_type"],
        created_at=row["created_at"],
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
    request = RunnerRequest(
        run_id=run_id,
        project_id=project["id"],
        owner_id=user["id"],
        repo_path=str(repo_path),
        repo_url=project["repo_url"],
        framework=project["framework"] or "fastapi",
        mode=settings.runner_mode,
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
        db.update_run(
            run_id,
            status=result.status,
            stage=result.stage,
            error_id=result.error_id,
        )
    except Exception:
        error_id = str(uuid.uuid4())
        logger.exception("pipeline run failed", extra={"error_id": error_id, "run_id": run_id})
        db.update_run(run_id, status="failed", stage="failed", error_id=error_id)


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
        try:
            _, repo_name, canonical = validate_github_url(payload.repo_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        name = (payload.name or repo_name).strip()
        if not name or len(name) > 100 or any(ord(ch) < 0x20 for ch in name):
            raise HTTPException(status_code=422, detail="invalid project name")
        project = database.create_project(
            user["id"], name, canonical, None, "cloning", "{}"
        )
        workspace = Path(settings.workspace_root) / project["id"]
        try:
            pat = payload.github_pat.get_secret_value() if payload.github_pat else None
            app.state.clone_repository(canonical, workspace, pat=pat)
            report = detect_repository(workspace)
            database.update_project(
                project["id"],
                framework=report["framework"],
                status="ready" if report["supported"] else "unsupported",
                compatibility_json=compatibility_json(report),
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

    @app.post("/api/projects/{project_id}/runs", response_model=RunOut, status_code=202)
    def start_run(
        project_id: str,
        background_tasks: BackgroundTasks,
        request: Request,
        user: UserDep,
        _: CsrfDep,
    ) -> RunOut:
        project = _project_or_404(database, project_id, user)
        if project["status"] != "ready":
            raise HTTPException(status_code=409, detail="Project is not ready for a run")
        run = database.create_run(project_id, user["id"])
        database.log_audit(
            user["id"], "run.start", run["id"], request.client.host if request.client else None
        )
        background_tasks.add_task(_execute_run, app, run["id"], project, user)
        return _run_out(run)

    @app.get("/api/runs/{run_id}", response_model=RunOut)
    def get_run(run_id: str, user: UserDep) -> RunOut:
        return _run_out(_run_or_404(database, run_id, user))

    @app.get("/api/runs/{run_id}/events")
    def run_events(
        run_id: str, user: UserDep
    ) -> StreamingResponse:
        run = _run_or_404(database, run_id, user)

        def events():
            yield "event: status\n"
            yield f"data: {json.dumps(_run_out(run).model_dump())}\n\n"
            yield "event: done\n"
            yield "data: {}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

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
        database.add_chat_message(session_id, user["id"], "user", message)
        context = _chat_context(database, project, user)
        reply = app.state.chat_provider.reply(message, context)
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
