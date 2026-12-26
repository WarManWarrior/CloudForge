"""Sprint 9 control-plane security and contract tests (binary-free)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import yaml
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloudforge.control_plane.app import create_app
from cloudforge.control_plane.chat import FallbackProvider, build_provider
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.models import SimulationRequest
from cloudforge.control_plane.runner import (
    HttpRunnerClient,
    RunnerArtifact,
    RunnerGateEvidence,
    RunnerRequest,
    RunnerResult,
    create_runner_app,
)
from cloudforge.control_plane.security import (
    hash_password,
    validate_github_url,
    validate_password,
    validate_username,
    verify_password,
)
from cloudforge.control_plane.services import GitHubPRError, detect_repository
from cloudforge.control_plane.settings import Settings
from cloudforge.control_plane.simulations import simulate_holt_series

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "test",
        "debug": False,
        "jwt_secret": SecretStr("j" * 64),
        "runner_token": SecretStr("r" * 64),
        "cookie_secure": False,
        "cors_origins": ["https://app.example"],
        "db_path": tmp_path / "cloudforge.db",
        "artifact_root": tmp_path / "artifacts",
        "workspace_root": tmp_path / "workspace",
        "evidence_root": REPO_ROOT / "artifacts",
        "benchmark_root": REPO_ROOT / "benchmarks",
        "runner_url": "http://runner:8001",
        "runner_mode": "simulation",
        "chat_provider": "fallback",
        "auth_rate_limit": 100,
        "chat_rate_limit": 100,
        "project_rate_limit": 100,
        "rate_window_seconds": 60,
    }
    values.update(overrides)
    return Settings(**values)


class FakeRunnerClient:
    def start_run(self, request: RunnerRequest) -> RunnerResult:
        content = "FROM scratch\n"
        evidence = json.dumps(
            {
                "execution_mode": "calibrated_simulation",
                "metric_source": "simulated_samples",
                "run_id": request.run_id,
            }
        )
        return RunnerResult(
            artifacts=[
                RunnerArtifact(name="Dockerfile", content=content, media_type="text/plain")
            ],
            gate_evidence=[
                RunnerGateEvidence(
                    gate="C",
                    content=evidence,
                    execution_mode="calibrated_simulation",
                    metric_source="simulated_samples",
                )
            ],
            route_intelligence=[
                {
                    "route_id": f"{request.framework}:GET:/health",
                    "framework": request.framework,
                    "method": "GET",
                    "path": "/health",
                    "handler_name": "health",
                    "static_cpu_score": 1.0,
                    "static_mem_score": 1.0,
                    "w_cpu_static": 0.001,
                    "w_mem_static": 100.0,
                    "w_cpu_cal": None,
                    "w_mem_cal": None,
                }
            ],
            calibration_summary={
                "available": False,
                "source": "not_measured",
                "fallback_cpu": False,
                "fallback_memory": False,
            },
        )


class FakePRService:
    def __init__(self) -> None:
        self.last_pat: str | None = None

    def create_pull_request(self, repo_url: str, pat: str, **kwargs: Any) -> str:
        self.last_pat = pat
        return "https://github.com/owner/repo/pull/1"

    def check_pull_request(self, repo_url: str, **kwargs: Any) -> dict[str, Any]:
        self.checks = getattr(self, "checks", 0) + 1
        return {
            "state": "open",
            "url": "https://github.com/owner/repo/pull/1",
            "expected": len(kwargs["files"]),
            "checked_at": "2026-01-01T00:00:00+00:00",
        }


def fake_clone(repo_url: str, destination: Path, *, pat: str | None = None) -> str:
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "app.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8"
    )
    (destination / "requirements.txt").write_text("fastapi==0.165.1\n", encoding="utf-8")
    return repo_url


def build_client(tmp_path: Path, **overrides: Any):
    settings = make_settings(tmp_path, **overrides)
    db = Database(settings.db_path)
    app = create_app(
        settings,
        db=db,
        runner_client=FakeRunnerClient(),
        chat_provider=FallbackProvider(),
    )
    app.state.clone_repository = fake_clone
    app.state.pr_service = FakePRService()
    return TestClient(app), app, db, settings


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post(
        "/api/auth/register", json={"username": username, "password": password}
    )
    assert response.status_code == 201, response.text
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("cf_csrf")
    assert csrf
    return {"X-CSRF-Token": csrf}


def make_project(client: TestClient, headers: dict[str, str], name: str = "demo") -> dict:
    response = client.post(
        "/api/projects",
        json={"repo_url": "https://github.com/owner/repo", "name": name},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_argon2id_password_storage_and_login_cookies(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    user = db.get_user_by_username("alice")
    assert user is not None
    assert user["password_hash"].startswith("$argon2id$")
    assert user["password_hash"] != PASSWORD
    assert verify_password(user["password_hash"], PASSWORD)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    set_cookie = response.request.headers.get("cookie", "")
    assert "cf_access" in set_cookie
    login_response = client.post(
        "/api/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    cookies = login_response.headers.get_list("set-cookie")
    assert any(
        "cf_access" in cookie and "httponly" in cookie.lower() for cookie in cookies
    )
    assert any("samesite=lax" in cookie.lower() for cookie in cookies)
    assert headers


def test_jwt_tamper_and_refresh_rotation(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    login(client, "alice")
    original_access = client.cookies.get("cf_access")
    client.cookies.set("cf_access", original_access + "tampered")
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set("cf_access", original_access)
    old_refresh = client.cookies.get("cf_refresh")
    response = client.post("/api/auth/refresh")
    assert response.status_code == 200, response.text
    new_refresh = client.cookies.get("cf_refresh")
    assert new_refresh and new_refresh != old_refresh
    client.cookies.set("cf_refresh", old_refresh)
    assert client.post("/api/auth/refresh").status_code == 401


def test_production_secret_fail_closed() -> None:
    with pytest.raises(ValueError):
        Settings(
            env="production",
            db_path=Path("/var/lib/cloudforge/cloudforge.db"),
            cookie_secure=True,
            cors_origins=["https://app.example"],
            runner_token=SecretStr("r" * 64),
        ).validate()
    with pytest.raises(ValueError):
        Settings(
            env="production",
            db_path=Path("/var/lib/cloudforge/cloudforge.db"),
            jwt_secret=SecretStr("short"),
            cookie_secure=True,
            cors_origins=["https://app.example"],
            runner_token=SecretStr("r" * 64),
        ).validate()
    with pytest.raises(ValueError):
        Settings(
            env="production",
            db_path=Path("/var/lib/cloudforge/cloudforge.db"),
            jwt_secret=SecretStr("j" * 64),
            cookie_secure=True,
            cors_origins=["https://app.example"],
            runner_token=SecretStr("short"),
        ).validate()
    with pytest.raises(ValueError):
        Settings(
            env="production",
            db_path=Path("/var/lib/cloudforge/cloudforge.db"),
            jwt_secret=SecretStr("j" * 64),
            cookie_secure=True,
            cors_origins=["https://app.example"],
            runner_token=SecretStr("replace-with-a-random-runner-token-placeholder"),
            chat_provider="gemini",
            gemini_api_key=SecretStr("replace-with-key"),
        ).validate()


def test_csrf_required_for_mutations(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    response = client.post(
        "/api/projects",
        json={"repo_url": "https://github.com/owner/repo"},
    )
    assert response.status_code == 403
    response = client.post(
        "/api/projects",
        json={"repo_url": "https://github.com/owner/repo"},
        headers=headers,
    )
    assert response.status_code == 201


def test_admin_rbac_and_last_admin_protection(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    user_headers = login(client, "alice")
    admin = db.create_user("admin", hash_password(PASSWORD), "admin")
    client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert client.get("/api/admin/users").status_code == 200
    assert client.get("/api/admin/runs").status_code == 200
    client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD})
    assert client.get("/api/admin/users").status_code == 403
    client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    response = client.patch(
        f"/api/admin/users/{admin['id']}",
        json={"role": "user"},
        headers={"X-CSRF-Token": client.cookies.get("cf_csrf")},
    )
    assert response.status_code == 409
    assert user_headers
    assert app


def test_idor_cross_user_isolation(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    alice = login(client, "alice")
    project = make_project(client, alice)
    run_response = client.post(
        f"/api/projects/{project['id']}/runs", headers=alice
    )
    assert run_response.status_code == 202, run_response.text
    run = run_response.json()
    session_response = client.post(
        "/api/chat/sessions", json={"project_id": project["id"]}, headers=alice
    )
    assert session_response.status_code == 201
    session = session_response.json()
    db.create_user("admin", hash_password(PASSWORD), "admin")
    client.post("/api/auth/login", json={"username": "alice", "password": PASSWORD})
    alice = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    client.cookies.clear()
    bob = login(client, "bob")
    assert client.get(f"/api/projects/{project['id']}").status_code == 404
    assert client.get(f"/api/runs/{run['id']}").status_code == 404
    assert client.get(f"/api/chat/sessions/{session['id']}").status_code == 404
    assert (
        client.post(
            f"/api/chat/sessions/{session['id']}/messages",
            json={"message": "hello"},
            headers=bob,
        ).status_code
        == 404
    )
    client.cookies.clear()
    client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    assert client.get(f"/api/projects/{project['id']}").status_code == 200
    assert client.get(f"/api/runs/{run['id']}").status_code == 200
    assert client.get(f"/api/chat/sessions/{session['id']}").status_code == 200
    assert alice


def test_github_url_and_input_validation() -> None:
    assert validate_github_url("https://github.com/Owner/Repo.git") == (
        "Owner",
        "Repo",
        "https://github.com/Owner/Repo",
    )
    invalid = [
        "http://github.com/owner/repo",
        "file:///etc/passwd",
        "ssh://github.com/owner/repo",
        "https://user:pass@github.com/owner/repo",
        "https://github.com:443/owner/repo",
        "https://github.com/owner/repo?x=1",
        "https://github.com/owner/repo/extra",
        "https://github.com.evil/owner/repo",
        "https://169.254.169.254/owner/repo",
        "https://github.com/owner/repo;rm -rf /",
        "https://github.com/owner/..",
        "https://github.com/../repo",
    ]
    for url in invalid:
        with pytest.raises(ValueError):
            validate_github_url(url)
    assert validate_username("Alice") == "alice"
    with pytest.raises(ValueError):
        validate_username("a b")
    with pytest.raises(ValueError):
        validate_password("short")
    with pytest.raises(ValueError):
        validate_password("password123")


def test_validation_errors_do_not_echo_secret_inputs(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    secret = "x" * 129
    response = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": secret},
    )
    assert response.status_code == 422
    assert secret not in response.text


def test_xss_payload_is_json_and_csp_protected(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    session = client.post(
        "/api/chat/sessions", json={"project_id": project["id"]}, headers=headers
    ).json()
    response = client.post(
        f"/api/chat/sessions/{session['id']}/messages",
        json={"message": "<script>alert('xss')</script>"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    payload = response.json()
    assert set(payload) == {"reply", "suggested_prompts", "deep_links", "provider"}
    assert payload["provider"] == "fallback"


def test_sql_injection_is_parameterized_and_project_name_is_data(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    assert db.get_user_by_username("' OR 1=1 --") is None
    headers = login(client, "alice")
    project = make_project(client, headers, name="x' OR 1=1 --")
    assert project["name"] == "x' OR 1=1 --"
    assert len(client.get("/api/projects").json()) == 1


def test_rate_limit_returns_429(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path, auth_rate_limit=2)
    payload = {"username": "alice", "password": PASSWORD}
    assert client.post("/api/auth/login", json=payload).status_code == 401
    assert client.post("/api/auth/login", json=payload).status_code == 401
    response = client.post("/api/auth/login", json=payload)
    assert response.status_code == 429
    assert response.headers["Retry-After"]


def test_cors_and_security_headers(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    allowed = client.get("/healthz", headers={"Origin": "https://app.example"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://app.example"
    assert allowed.headers["x-content-type-options"] == "nosniff"
    assert allowed.headers["x-frame-options"] == "DENY"
    assert allowed.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "permissions-policy" in allowed.headers
    denied = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in denied.headers


def test_debug_off_and_unhandled_error_masking(tmp_path: Path) -> None:
    client, app, _db, _settings = build_client(tmp_path)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    client.close()
    client = TestClient(app, raise_server_exceptions=False)

    @app.get("/api/_test/boom")
    def boom() -> None:
        raise RuntimeError("SELECT * FROM secrets")

    response = client.get("/api/_test/boom")
    assert response.status_code == 500
    payload = response.json()
    assert "error_id" in payload
    assert payload["message"] == "Internal server error"
    assert "SELECT" not in response.text


def test_chat_contract_and_no_secret_leakage(tmp_path: Path) -> None:
    client, _app, _db, settings = build_client(
        tmp_path, chat_provider="fallback"
    )
    assert build_provider(settings).name == "fallback"
    headers = login(client, "alice")
    project = make_project(client, headers)
    session = client.post(
        "/api/chat/sessions", json={"project_id": project["id"]}, headers=headers
    )
    assert session.status_code == 201
    session_id = session.json()["id"]
    response = client.post(
        f"/api/chat/sessions/{session_id}/messages",
        json={"message": "What should I do next?"},
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"reply", "suggested_prompts", "deep_links", "provider"}
    assert payload["provider"] == "fallback"
    assert any("/projects/" in link for link in payload["deep_links"])
    assert "GEMINI_API_KEY" not in response.text
    assert "github_pat" not in response.text


def test_pipeline_artifacts_and_gate_evidence(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 202, response.text
    run = response.json()
    status = client.get(f"/api/runs/{run['id']}")
    assert status.status_code == 200
    run_row = status.json()
    assert run_row["status"] == "completed"
    assert run_row["execution_mode"] == "calibrated_simulation"
    assert run_row["metric_source"] == "simulated_samples"
    artifacts = client.get(f"/api/runs/{run['id']}/artifacts")
    assert artifacts.status_code == 200
    assert artifacts.json()
    events = client.get(f"/api/runs/{run['id']}/events")
    assert events.status_code == 200
    assert "text/event-stream" in events.headers["content-type"]
    gate = client.get(f"/api/projects/{project['id']}/gates/C")
    assert gate.status_code == 200
    evidence = gate.json()
    assert evidence["execution_mode"] == "calibrated_simulation"
    assert evidence["metric_source"] == "simulated_samples"
    intelligence = client.get(f"/api/runs/{run['id']}/intelligence")
    assert intelligence.status_code == 200
    route_payload = intelligence.json()
    assert route_payload["routes"][0]["path"] == "/health"
    assert route_payload["calibration"]["available"] is False
    event_stream = client.get(f"/api/runs/{run['id']}/events")
    assert event_stream.status_code == 200
    assert "event: progress" in event_stream.text
    assert "event: done" in event_stream.text


def test_chat_ui_context_rejects_foreign_project_and_run_ids(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    session = client.post(
        "/api/chat/sessions",
        json={"project_id": project["id"]},
        headers=headers,
    ).json()
    foreign_project_context = client.post(
        f"/api/chat/sessions/{session['id']}/messages",
        json={
            "message": "Show another project",
            "ui_context": {
                "page": "/projects/foreign/routes",
                "project_id": "foreign-project",
            },
        },
        headers=headers,
    )
    assert foreign_project_context.status_code == 404
    unsafe_page_context = client.post(
        f"/api/chat/sessions/{session['id']}/messages",
        json={
            "message": "Open a page",
            "ui_context": {"page": "https://evil.example/"},
        },
        headers=headers,
    )
    assert unsafe_page_context.status_code == 422


def test_builtin_project_onboarding_and_policy_allowlist_validation(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    response = client.post(
        "/api/projects",
        json={
            "source_kind": "builtin",
            "builtin_app": "fastapi",
            "name": "Built-in FastAPI",
            "network_policy_egress_allowlist": [
                {"cidr": "203.0.113.0/24", "ports": [443], "protocol": "TCP"}
            ],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    project = response.json()
    assert project["source_kind"] == "builtin"
    assert project["framework"] == "fastapi"
    assert project["network_policy_egress_allowlist"] == [
        {"cidr": "203.0.113.0/24", "ports": [443], "protocol": "TCP"}
    ]


def test_project_runs_gate_summary_and_runner_callback(tmp_path: Path) -> None:
    client, app, db, settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()
    runs = client.get(f"/api/projects/{project['id']}/runs")
    assert runs.status_code == 200
    assert runs.json()[0]["id"] == run["id"]
    summary = client.get("/api/gates/summary")
    assert summary.status_code == 200
    summary_payload = summary.json()
    assert summary_payload["gate_a"]["attempt_id"] == "20261204T072257Z-cycle1-7cf2d8c"
    assert summary_payload["gate_c"]["execution_mode"] == "calibrated_simulation"
    callback = client.post(
        f"/internal/runs/{run['id']}/events",
        json={
            "stage": "stage3a",
            "status": "started",
            "detail": "Callback test",
            "execution_mode": "calibrated_simulation",
            "metric_source": "simulated_samples",
        },
        headers={"X-CloudForge-Runner-Token": settings.runner_token_value()},
    )
    assert callback.status_code == 202
    run_row = db.get_run(run["id"], "", is_admin=True)
    assert run_row is not None
    events = db.list_pipeline_events(run["id"], run_row["owner_id"], is_admin=True)
    assert any(event["detail"] == "Callback test" for event in events)

    assert app


def test_admin_runs_audit_artifact_and_pr_endpoints(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()
    artifacts = client.get(f"/api/runs/{run['id']}/artifacts").json()
    artifact = client.get(f"/api/artifacts/{artifacts[0]['id']}")
    assert artifact.status_code == 200
    pr = client.post(
        f"/api/runs/{run['id']}/pr",
        json={"github_pat": "ghp_ephemeral", "title": "Review", "body": "Generated"},
        headers=headers,
    )
    assert pr.status_code == 200
    assert pr.json()["pr_url"].startswith("https://github.com/")
    admin = db.create_user("admin", hash_password(PASSWORD), "admin")
    client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    admin_headers = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    assert client.get("/api/admin/runs").status_code == 200
    assert client.get("/api/admin/audit").status_code == 200
    assert (
        client.patch(
            f"/api/admin/users/{admin['id']}",
            json={"disabled": False},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert app.state.pr_service.last_pat == "ghp_ephemeral"


def test_chat_session_read_and_safe_deep_links(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    session = client.post(
        "/api/chat/sessions", json={"project_id": project["id"]}, headers=headers
    ).json()
    reply = client.post(
        f"/api/chat/sessions/{session['id']}/messages",
        json={
            "message": "What next?",
            "ui_context": {"page": f"/projects/{project['id']}/routes"},
        },
        headers=headers,
    )
    assert reply.status_code == 200
    assert all(link.startswith("/") for link in reply.json()["deep_links"])
    fetched = client.get(f"/api/chat/sessions/{session['id']}")
    assert fetched.status_code == 200
    assert len(fetched.json()["messages"]) == 2


def test_settings_from_env_and_validate_ui_page(monkeypatch, tmp_path: Path) -> None:
    from cloudforge.control_plane.security import is_safe_deep_link, validate_ui_page
    from cloudforge.control_plane.settings import Settings

    monkeypatch.setenv("CLOUDFORGE_ENV", "test")
    monkeypatch.setenv("CLOUDFORGE_DB_PATH", str(tmp_path / "db.sqlite"))
    settings = Settings.from_env()
    assert settings.env == "test"
    assert settings.jwt_secret_value()
    assert settings.runner_token_value()
    assert validate_ui_page("/projects/abc/artifacts") == "/projects/abc/artifacts"
    assert is_safe_deep_link("/projects/abc/artifacts?run=run-1")
    assert not is_safe_deep_link("/projects/abc/artifacts?redirect=https://evil.example")
    assert is_safe_deep_link("/evidence")
    assert not is_safe_deep_link("https://evil.example/")




def test_simulation_series_contract(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    response = client.post(
        "/api/simulations/holt",
        json={
            "scenario": "S3",
            "app": "fastapi",
            "arm": "Arm-G-cloudforge-full",
            "seed": 101,
            "ticks": 8,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["execution_mode"] == "calibrated_simulation"
    assert payload["metric_source"] == "simulated_samples"
    assert len(payload["series"]) == 8
    first = payload["series"][0]
    assert {
        "tick",
        "rps",
        "l_cpu",
        "l_hat_cpu",
        "desired_replicas",
        "active_replicas",
        "boot_window_active",
        "shed_429",
        "ewma_cpu",
        "throttle_ratio",
    } <= set(first)


def test_runner_token_and_shared_token_auth(tmp_path: Path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(
        "cloudforge.control_plane.runner.execute_pipeline",
        lambda settings, request: RunnerResult(),
    )
    runner = create_runner_app(settings)
    client = TestClient(runner)
    payload = {
        "run_id": "run-1",
        "project_id": "project-1",
        "owner_id": "owner-1",
        "repo_path": str(tmp_path),
        "repo_url": "https://github.com/owner/repo",
        "framework": "fastapi",
        "mode": "simulation",
    }
    assert client.post("/internal/runs", json=payload).status_code == 401
    assert (
        client.post(
            "/internal/runs",
            json=payload,
            headers={"X-CloudForge-Runner-Token": "wrong"},
        ).status_code
        == 401
    )
    response = client.post(
        "/internal/runs",
        json=payload,
        headers={"X-CloudForge-Runner-Token": settings.runner_token_value()},
    )
    assert response.status_code == 200


def test_http_runner_client_sends_token(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(request.headers)
        return httpx.Response(
            200,
            json=RunnerResult().model_dump(),
        )

    client = HttpRunnerClient(
        settings, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    result = client.start_run(
        RunnerRequest(
            run_id="run-1",
            project_id="project-1",
            owner_id="owner-1",
            repo_path=str(tmp_path),
            repo_url="https://github.com/owner/repo",
            framework="fastapi",
            mode="simulation",
        )
    )
    assert result.status == "completed"
    assert captured["x-cloudforge-runner-token"] == settings.runner_token_value()


def test_detector_reports_react_phase1_only(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^19.0.0"}}), encoding="utf-8"
    )
    report = detect_repository(tmp_path)
    assert report["supported"] is True
    assert report["support_tier"] == "tier3_phase1_only"
    assert report["diagnostic_code"] == "phase1_only"
    assert "Phase 1" in report["diagnostic_message"]


def test_admin_cli_creates_admin_without_environment_password(tmp_path: Path) -> None:
    from cloudforge.cli.admin import create_admin

    db = Database(tmp_path / "db.sqlite")
    db.initialize()
    user = create_admin(db, "admin", PASSWORD)
    assert user["role"] == "admin"
    assert db.get_user_by_username("admin")["password_hash"].startswith("$argon2id$")
    with pytest.raises(ValueError):
        create_admin(db, "admin", PASSWORD)


def test_simulate_holt_series_reads_real_calibration(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    result = simulate_holt_series(
        settings,
        SimulationRequest(scenario="S1", app="fastapi", seed=101, ticks=4),
    )
    assert result.execution_mode == "calibrated_simulation"
    assert len(result.series) == 4


def test_aws_deploy_files_harden_services() -> None:
    compose = yaml.safe_load(
        (REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml").read_text(
            encoding="utf-8"
        )
    )
    services = compose["services"]
    assert "ports" not in services["api"]
    assert "ports" not in services["runner"]
    assert services["nginx"]["ports"] == ["80:8080", "443:8443"]
    api = services["api"]
    assert api["read_only"] is True
    assert "ALL" in api["cap_drop"]
    assert "cloudforge-data:/var/lib/cloudforge/data" in api["volumes"]
    assert "cloudforge-deployments:/var/lib/cloudforge/deployments" in api["volumes"]
    assert "cloudforge-workspaces:/var/lib/cloudforge/workspaces" in api["volumes"]
    environment = api["environment"]
    assert environment["CLOUDFORGE_DB_PATH"] == (
        "/var/lib/cloudforge/data/cloudforge.db"
    )
    assert environment["CLOUDFORGE_DEPLOY_WORKSPACE_ROOT"] == (
        "/var/lib/cloudforge/deployments"
    )
    assert environment["CLOUDFORGE_WORKSPACE_ROOT"] == (
        "/var/lib/cloudforge/workspaces"
    )
    assert environment["CLOUDFORGE_DEPLOY_MODE"] == (
        "${CLOUDFORGE_DEPLOY_MODE:-live}"
    )
    assert environment["CLOUDFORGE_AWS_VERIFY_MODE"] == (
        "${CLOUDFORGE_AWS_VERIFY_MODE:-live}"
    )
    assert environment["CLOUDFORGE_ECS_AUTOSCALER_ENABLED"] == "true"
    assert environment["CLOUDFORGE_COOKIE_SECURE"] == (
        "${CLOUDFORGE_COOKIE_SECURE:-true}"
    )
    assert "/health" in api["healthcheck"]["test"][-1]
    runner = services["runner"]
    assert "cloudforge-data:/var/lib/cloudforge/data" not in runner["volumes"]
    assert "cloudforge-workspaces:/var/lib/cloudforge/workspaces" in runner["volumes"]
    # The runner must never receive the host Docker socket; it talks to the
    # daemon only through the restricted proxy.
    assert not any("/var/run/docker.sock" in volume for volume in runner["volumes"])
    assert "group_add" not in runner
    assert runner["environment"]["DOCKER_HOST"] == "tcp://docker-socket-proxy:2375"
    assert runner["environment"]["CLOUDFORGE_APPROVED_DOCKER_HOST"] == (
        "tcp://docker-socket-proxy:2375"
    )
    assert runner["depends_on"]["docker-socket-proxy"]["condition"] == "service_healthy"
    proxy = services["docker-socket-proxy"]
    assert "ALL" in proxy["cap_drop"]
    assert "no-new-privileges:true" in proxy["security_opt"]
    assert proxy["environment"]["BUILD"] == "1"
    assert proxy["environment"]["EXEC"] == "0"
    assert "wget" in proxy["healthcheck"]["test"][-1]
    assert any("/var/run/docker.sock" in volume for volume in proxy["volumes"])
    assert api["environment"]["DOCKER_HOST"] == "tcp://docker-socket-proxy:2375"
    assert api["environment"]["DOCKER_CONFIG"] == "/tmp/cloudforge-docker-config"
    nginx = (
        (REPO_ROOT / "deploy" / "aws" / "nginx.conf").read_text(encoding="utf-8")
        + (REPO_ROOT / "deploy" / "aws" / "default.conf.template").read_text(
            encoding="utf-8"
        )
    )
    for token in (
        "limit_req_zone",
        "autoindex off",
        "server_tokens off",
        "Strict-Transport-Security",
        "Content-Security-Policy",
        "/.git",
        ".db",
        ".sqlite",
        "cloudforge_forwarded_proto",
        "$http_x_forwarded_proto",
        "resolver 127.0.0.11",
        "$api_upstream$request_uri",
    ):
        assert token in nginx
    env_example = (REPO_ROOT / "deploy" / "aws" / ".env.example").read_text(
        encoding="utf-8"
    )
    assert "CLOUDFORGE_CHAT_PROVIDER=gemini" in env_example
    assert "replace-with" in env_example
    assert "AKIA" not in env_example
    assert "sk-" not in env_example
    assert "instance profile" in env_example.lower()
    assert "CLOUDFORGE_CFN_TEMPLATE_URL=https://" in env_example
    assert "CLOUDFORGE_DEPLOY_MODE=live" in env_example
    assert "CLOUDFORGE_ECS_AUTOSCALER_ENABLED=true" in env_example

    dockerfile_api = (
        REPO_ROOT / "deploy" / "aws" / "Dockerfile.api"
    ).read_text(encoding="utf-8")
    for token in (
        "sha256sum -c",
        "terraform_${TERRAFORM_VERSION}_linux_amd64.zip",
        "awscli-exe-linux-x86_64",
        "docker-${DOCKER_CLI_VERSION}.tgz",
        "USER 10001",
        "HEALTHCHECK",
        '"--workers", "1"',
    ):
        assert token in dockerfile_api
    dockerfile_web = (
        REPO_ROOT / "deploy" / "aws" / "Dockerfile.web"
    ).read_text(encoding="utf-8")
    assert "nginx-unprivileged" in dockerfile_web
    assert "HEALTHCHECK" in dockerfile_web
    assert services["api"]["logging"]["options"]["max-size"] == "10m"
    assert services["nginx"]["logging"]["options"]["max-file"] == "3"


class _DuplicateKeyLoader(yaml.SafeLoader):
    """SafeLoader that fails on duplicate mapping keys instead of last-wins."""


def _construct_unique_mapping(
    loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[str, Any]:
    loader.flatten_mapping(node)
    mapping: dict[str, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_DuplicateKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def test_aws_compose_rejects_duplicate_keys() -> None:
    path = REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml"
    with path.open("r", encoding="utf-8") as handle:
        compose = yaml.load(handle, Loader=_DuplicateKeyLoader)

    runner = compose["services"]["runner"]
    assert runner["environment"]["CLOUDFORGE_DOCKER_CONFIG"] == (
        "/tmp/cloudforge-docker-config"
    )


def test_tiered_project_patch_overrides_and_acknowledgment(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    assert project["support_tier"] == "tier1_native"
    assert project["support_diagnostics"]["diagnostic_code"] == "ready"

    patched = client.patch(
        f"/api/projects/{project['id']}",
        json={
            "stateless_confirmed": True,
            "relaxed_security_context": True,
            "acknowledge_relaxed_security": True,
            "port_override": 8080,
            "health_path_override": "/healthz",
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    payload = patched.json()
    assert payload["stateless_confirmed"] is True
    assert payload["relaxed_security_context"] is True
    assert payload["port_override"] == 8080
    assert payload["health_path_override"] == "/healthz"

    rejected = client.patch(
        f"/api/projects/{project['id']}",
        json={"relaxed_security_context": True, "acknowledge_relaxed_security": False},
        headers=headers,
    )
    assert rejected.status_code == 422


def test_builder_required_project_returns_structured_diagnostic(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    owner = db.get_user_by_username("alice")
    assert owner is not None
    project = db.create_project(
        owner["id"],
        "go-app",
        "builtin://go",
        None,
        "requires_builder_or_dockerfile",
        "{}",
        support_tier="tier2_universal",
        support_diagnostics_json=json.dumps(
            {
                "diagnostic_code": "requires_builder_or_dockerfile",
                "diagnostic_message": "Add a Dockerfile or wait for Sprint 11C.",
            }
        ),
    )
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "requires_builder_or_dockerfile"
    assert detail["support_tier"] == "tier2_universal"


def test_phase1_only_run_is_labeled_without_calibration(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    owner = db.get_user_by_username("alice")
    assert owner is not None
    project = db.create_project(
        owner["id"],
        "spa",
        "builtin://spa",
        "react",
        "ready",
        "{}",
        support_tier="tier3_phase1_only",
        support_diagnostics_json=json.dumps({"diagnostic_code": "phase1_only"}),
    )
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 202, response.text
    payload = response.json()
    assert payload["execution_mode"] == "phase1_only"
    assert payload["metric_source"] == "not_measured"
    assert payload["support_tier"] == "tier3_phase1_only"


def test_start_run_refreshes_existing_github_workspace_before_pipeline(
    tmp_path: Path,
) -> None:
    client, app, _db, settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    refreshed: list[tuple[str, Path]] = []

    def fake_refresh(repo_url: str, workspace: Path, **kwargs: Any) -> str:
        refreshed.append((repo_url, Path(workspace)))
        return repo_url

    app.state.refresh_repository = fake_refresh
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 202, response.text
    assert refreshed == [
        (project["repo_url"], Path(settings.workspace_root) / project["id"])
    ]


def test_start_run_surfaces_workspace_refresh_failure(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)

    def failing_refresh(*args: Any, **kwargs: Any) -> str:
        raise ValueError(
            "repository refresh failed during git fetch: fatal: Authentication failed"
        )

    app.state.refresh_repository = failing_refresh
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "Repository refresh failed" in detail
    assert "Authentication failed" in detail
    assert db.list_project_runs(project["id"], "alice") == []


def test_phase1_fallback_result_is_persisted_with_redacted_diagnostic(
    tmp_path: Path,
) -> None:
    client, app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")

    class FallbackRunner:
        def start_run(self, request: RunnerRequest) -> RunnerResult:
            return RunnerResult(
                status="completed",
                stage="phase1_fallback",
                execution_mode="phase1_fallback",
                metric_source="not_measured",
                support_tier="phase1_fallback",
                phase1_fallback=True,
                startup_diagnostic=(
                    "Exit code: 1\nLogs:\n"
                    "ModuleNotFoundError: No module named 'cloudforge'"
                ),
                diagnostic_code="phase1_fallback",
                route_intelligence=[
                    {
                        "route_id": "fastapi:GET:/health",
                        "framework": "fastapi",
                        "method": "GET",
                        "path": "/health",
                        "handler_name": "health",
                        "static_cpu_score": 1.0,
                        "static_mem_score": 1.0,
                        "w_cpu_static": 0.001,
                        "w_mem_static": 100.0,
                        "w_cpu_cal": None,
                        "w_mem_cal": None,
                    }
                ],
                calibration_summary={
                    "available": False,
                    "source": "not_measured",
                    "fallback_cpu": False,
                    "fallback_memory": False,
                },
                artifacts=[
                    RunnerArtifact(
                        name="Dockerfile", content="FROM scratch\n", media_type="text/plain"
                    )
                ],
            )

    app.state.runner_client = FallbackRunner()
    project = make_project(client, headers, name="fallback")
    started = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert started.status_code == 202, started.text
    run = client.get(f"/api/runs/{started.json()['id']}")
    assert run.status_code == 200
    payload = run.json()
    assert payload["status"] == "completed"
    assert payload["stage"] == "phase1_fallback"
    assert payload["support_tier"] == "phase1_fallback"
    assert payload["phase1_fallback"] is True
    assert payload["startup_diagnostic"] == (
        "Exit code: 1\nLogs:\nModuleNotFoundError: No module named 'cloudforge'"
    )
    assert db.get_run(payload["id"], "alice", is_admin=True) is not None

    intelligence = client.get(f"/api/runs/{payload['id']}/intelligence")
    assert intelligence.status_code == 200, intelligence.text
    report = intelligence.json()
    assert report["phase1_fallback"] is True
    assert report["execution_mode"] == "phase1_fallback"
    assert report["startup_diagnostic"] == payload["startup_diagnostic"]
    assert report["routes"][0]["route_id"] == "fastapi:GET:/health"
    assert report["routes"][0]["w_cpu_static"] == 0.001
    assert report["routes"][0]["w_cpu_cal"] is None
    assert report["routes"][0]["w_mem_cal"] is None
    assert report["calibration"]["available"] is False


def test_pr_endpoint_surfaces_actionable_github_error(tmp_path: Path) -> None:
    client, app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()

    class DeniedPRService:
        def create_pull_request(self, *args: Any, **kwargs: Any) -> str:
            raise GitHubPRError(
                "GitHub denied the pull request (403): Resource not accessible "
                "by personal access token. Check that the PAT has repository "
                "contents and pull-request write permissions and is authorized for SSO."
            )

    app.state.pr_service = DeniedPRService()
    response = client.post(
        f"/api/runs/{run['id']}/pr",
        json={"github_pat": "ghp_ephemeral", "title": "Review", "body": "Generated"},
        headers=headers,
    )
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail != "GitHub pull request failed"
    assert "403" in detail
    assert "Resource not accessible by personal access token" in detail
    assert "PAT" in detail


def test_public_registration_assigns_user_role_and_session_cookies(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    response = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "Alice@Example.com",
            "password": PASSWORD,
            "full_name": "Alice Example",
            "role": "admin",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["role"] == "user"
    assert body["email"] == "alice@example.com"
    assert body["full_name"] == "Alice Example"
    assert client.cookies.get("cf_access")
    assert client.cookies.get("cf_refresh")
    assert client.cookies.get("cf_csrf")
    user = db.get_user_by_username("alice")
    assert user is not None
    assert user["role"] == "user"
    assert user["email"] == "alice@example.com"
    assert user["is_active"] == 1
    assert user["password_hash"].startswith("$argon2id$")
    assert client.get("/api/auth/me").status_code == 200


def test_public_registration_rejects_duplicate_username_and_email(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    first = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "password": PASSWORD,
        },
    )
    assert first.status_code == 201, first.text
    duplicate_username = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": PASSWORD},
    )
    assert duplicate_username.status_code == 409
    duplicate_email = client.post(
        "/api/auth/register",
        json={
            "username": "bob",
            "email": "alice@example.com",
            "password": PASSWORD,
        },
    )
    assert duplicate_email.status_code == 409


def test_email_only_registration_and_login(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path)
    email = "selfserve@example.com"
    response = client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    assert response.json()["username"] == email
    client.cookies.clear()
    login = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    assert login.json()["username"] == email


def test_admin_login_requires_admin_role(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    registered = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": PASSWORD},
    )
    assert registered.status_code == 201
    regular_admin_attempt = client.post(
        "/api/admin/login", json={"username": "alice", "password": PASSWORD}
    )
    assert regular_admin_attempt.status_code == 403
    db.create_user("admin", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert admin_login.status_code == 200, admin_login.text
    assert admin_login.json()["role"] == "admin"
    assert client.cookies.get("cf_csrf")
    regular_login = client.post(
        "/api/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert regular_login.status_code == 200


def test_suspended_user_login_returns_403(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    registered = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": PASSWORD},
    )
    assert registered.status_code == 201
    user = db.get_user_by_username("alice")
    assert user is not None
    db.set_user_active(user["id"], False)
    client.cookies.clear()
    assert (
        client.post(
            "/api/auth/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 403
    )
    db.set_user_active(user["id"], True)
    assert (
        client.post(
            "/api/auth/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_admin_overview_and_user_list_are_admin_only(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers, name="demo")
    started = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert started.status_code == 202, started.text
    run = started.json()
    db.update_run(run["id"], status="failed")

    assert client.get("/api/admin/overview").status_code == 403
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/admin/projects").status_code == 403

    db.create_user("admin", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert admin_login.status_code == 200, admin_login.text
    csrf = client.cookies.get("cf_csrf")
    assert csrf

    overview = client.get("/api/admin/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json() == {
        "total_users": 2,
        "active_projects": 1,
        "total_runs": 1,
        "failed_runs": 1,
        "connected_aws_accounts": 0,
        "active_deployments": 0,
    }

    users = client.get("/api/admin/users")
    assert users.status_code == 200
    payload = users.json()
    assert all("password_hash" not in item for item in payload)
    alice = next(item for item in payload if item["username"] == "alice")
    assert alice["role"] == "user"
    assert alice["is_active"] is True
    assert alice["project_count"] == 1
    admin = next(item for item in payload if item["username"] == "admin")
    assert admin["role"] == "admin"
    assert admin["is_active"] is True

    projects = client.get("/api/admin/projects")
    assert projects.status_code == 200
    row = projects.json()[0]
    assert row["owner_username"] == "alice"
    assert row["latest_run_status"] == "failed"


def test_admin_cannot_deactivate_self(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    admin = db.create_user("admin", hash_password(PASSWORD), "admin")
    login_response = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert login_response.status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    for payload in ({"is_active": False}, {"disabled": True}):
        response = client.patch(
            f"/api/admin/users/{admin['id']}", json=payload, headers=headers
        )
        assert response.status_code == 409
    assert db.get_user_by_id(admin["id"])["is_active"] == 1


def test_user_schema_migration_preserves_disabled_and_adds_is_active(tmp_path: Path) -> None:
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
            token_version INTEGER NOT NULL DEFAULT 0,
            disabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "INSERT INTO users "
        "(id, username, password_hash, role, token_version, disabled, created_at) "
        "VALUES (?, ?, ?, ?, 0, 1, ?)",
        ("legacy-id", "legacy", hash_password(PASSWORD), "user", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    db = Database(path)
    db.initialize()
    legacy = db.get_user_by_username("legacy")
    assert legacy is not None
    assert legacy["is_active"] == 0
    assert legacy["disabled"] == 1
    assert "email" in legacy
    assert "full_name" in legacy
    fresh = db.create_user("modern", hash_password(PASSWORD), "user")
    assert fresh["is_active"] == 1


def test_admin_can_suspend_and_reactivate_a_user(tmp_path: Path) -> None:
    client, _app, db, _settings = build_client(tmp_path)
    login(client, "alice")
    alice = db.get_user_by_username("alice")
    assert alice is not None
    db.create_user("admin", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert admin_login.status_code == 200
    headers = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    suspended = client.patch(
        f"/api/admin/users/{alice['id']}",
        json={"is_active": False},
        headers=headers,
    )
    assert suspended.status_code == 200, suspended.text
    assert db.get_user_by_id(alice["id"])["is_active"] == 0
    client.cookies.clear()
    assert (
        client.post(
            "/api/auth/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/login", json={"username": "admin", "password": PASSWORD}
        ).status_code
        == 200
    )
    headers = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    reactivated = client.patch(
        f"/api/admin/users/{alice['id']}",
        json={"is_active": True},
        headers=headers,
    )
    assert reactivated.status_code == 200, reactivated.text
    assert db.get_user_by_id(alice["id"])["is_active"] == 1
    assert (
        client.post(
            "/api/auth/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 200
    )


CFN_TEMPLATE = REPO_ROOT / "deploy" / "aws" / "cloudforge-byo-aws-role.yaml"


class _CfnLoader(yaml.SafeLoader):
    pass


def _cfn_multi_constructor(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node)
    else:
        value = loader.construct_mapping(node)
    return {f"!{tag_suffix}": value}


_CfnLoader.add_multi_constructor("!", _cfn_multi_constructor)


def _aws_onboarding(
    client: TestClient, region: str = "ap-southeast-2", account_id: str | None = None
) -> dict:
    query = f"region={region}"
    if account_id is not None:
        query += f"&account_id={account_id}"
    response = client.get(f"/api/aws/onboarding?{query}")
    assert response.status_code == 200, response.text
    return response.json()


class _FakeSts:
    def __init__(self, account: str = "123456789012", error: Exception | None = None):
        self.account = account
        self.error = error

    def assume_role(self, **kwargs):
        if self.error is not None:
            raise self.error
        return {
            "Credentials": {
                "AccessKeyId": "ASIAFAKE",
                "SecretAccessKey": "fake-secret",
                "SessionToken": "fake-session",
            }
        }

    def get_caller_identity(self):
        return {"Account": self.account}

    def describe_log_groups(self, **kwargs):
        return {}

    describe_task_definition = list_tags_for_resource = describe_log_groups


def test_byo_aws_cloudformation_template_is_valid_and_scoped() -> None:
    template = yaml.load(CFN_TEMPLATE.read_text(encoding="utf-8"), Loader=_CfnLoader)
    assert template["AWSTemplateFormatVersion"] == "2010-09-09"
    assert template["Parameters"]["CloudForgeAccountId"]["AllowedPattern"] == r"^\d{12}$"
    assert template["Parameters"]["ExternalId"]["MinLength"] == 16
    assert "NoEcho" not in template["Parameters"]["ExternalId"]
    role = template["Resources"]["CloudForgeDeployerRole"]
    assert role["Type"] == "AWS::IAM::Role"
    assert role["Properties"]["RoleName"] == "CloudForgeDeployerRole"
    trust = role["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]
    assert trust["Principal"]["AWS"] == {
        "!Sub": "arn:aws:iam::${CloudForgeAccountId}:root"
    }
    assert trust["Condition"]["StringEquals"]["sts:ExternalId"] == {"!Ref": "ExternalId"}
    assert template["Outputs"]["CloudForgeRoleArn"]["Value"] == {
        "!GetAtt": "CloudForgeDeployerRole.Arn"
    }
    assert template["Outputs"]["AwsAccountId"]["Value"] == {"!Ref": "AWS::AccountId"}
    assert "cloudforge-*" in json.dumps(role["Properties"]["Policies"])
    statements = {
        item["Sid"]: item
        for item in role["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    }
    metrics = statements["CloudWatchMetricsReadOnly"]
    assert metrics["Effect"] == "Allow"
    assert set(metrics["Action"]) == {
        "cloudwatch:GetMetricData",
        "cloudwatch:ListMetrics",
    }
    assert metrics["Resource"] == "*"


def test_quick_create_url_is_only_generated_for_s3_object_urls(
    tmp_path: Path,
) -> None:
    from cloudforge.control_plane.app import _cloudformation_quick_create_url

    external_id = "cf-ext-" + "a" * 32
    rejected = (
        "https://raw.githubusercontent.com/acme/repo/main/role.yaml",
        "https://example.com/role.yaml",
        "",
        "http://bucket.s3.ap-southeast-2.amazonaws.com/role.yaml",
        "https://bucket.s3.ap-southeast-2.amazonaws.com/role.yaml?versionId=1",
        "https://bucket.s3.ap-southeast-2.amazonaws.com/role.yaml#fragment",
        "https://user:pass@bucket.s3.ap-southeast-2.amazonaws.com/role.yaml",
        "https://bucket.s3.ap-southeast-2.amazonaws.com:8443/role.yaml",
    )
    for template in rejected:
        settings = make_settings(tmp_path, cfn_template_url=template)
        assert (
            _cloudformation_quick_create_url(
                settings, "ap-southeast-2", external_id, "123456789012"
            )
            is None
        ), template

    accepted = (
        "https://bucket.s3.ap-southeast-2.amazonaws.com/role.yaml",
        "https://bucket.s3.amazonaws.com/role.yaml",
        "https://s3.ap-southeast-2.amazonaws.com/bucket/role.yaml",
        "https://s3.amazonaws.com/bucket/role.yaml",
    )
    for template in accepted:
        settings = make_settings(tmp_path, cfn_template_url=template)
        url = _cloudformation_quick_create_url(
            settings, "ap-southeast-2", external_id, "123456789012"
        )
        assert url is not None, template
        params = parse_qs(urlsplit(url).fragment.split("?", 1)[1])
        assert params["templateURL"] == [template]


def test_production_rejects_non_s3_cfn_template_url() -> None:
    with pytest.raises(ValueError, match="S3"):
        Settings(
            env="production",
            cfn_template_url="https://example.com/cloudforge-byo-aws-role.yaml",
        ).validate()


def test_byo_aws_template_resolves_when_package_is_installed(tmp_path: Path) -> None:
    from cloudforge.control_plane.app import _resolve_byo_aws_template

    app_root = tmp_path / "app"
    expected = app_root / "deploy" / "aws" / "cloudforge-byo-aws-role.yaml"
    expected.parent.mkdir(parents=True)
    expected.write_text("Resources: {}\n", encoding="utf-8")
    installed_module = (
        tmp_path
        / "venv"
        / "lib"
        / "python3.12"
        / "site-packages"
        / "cloudforge"
        / "control_plane"
        / "app.py"
    )
    resolved = _resolve_byo_aws_template(installed_module, app_root=app_root)
    assert resolved == expected


def test_byo_aws_onboarding_builds_quick_create_url_and_serves_template(
    tmp_path: Path,
) -> None:
    client, _app, _db, settings = build_client(
        tmp_path,
        aws_verify_mode="mock",
        cfn_template_url="https://cloudforge-templates.s3.ap-southeast-2.amazonaws.com/cloudforge-byo-aws-role.yaml",
    )
    login(client, "alice")
    body = _aws_onboarding(client, account_id="227214487304")
    assert re.fullmatch(r"cf-ext-[0-9a-f]{32}", body["external_id"])
    assert body["cloudforge_account_id"] == "227214487304"
    assert body["template_url"] == "/api/aws/cloudformation-template"

    url = urlsplit(body["quick_create_url"])
    assert url.scheme == "https"
    assert url.netloc == "ap-southeast-2.console.aws.amazon.com"
    assert url.fragment.startswith("/stacks/quickcreate?")
    params = parse_qs(url.fragment.split("?", 1)[1])
    assert params["templateURL"] == [settings.cfn_template_url]
    assert params["stackName"] == ["cloudforge-deployer"]
    assert params["param_CloudForgeAccountId"] == ["227214487304"]
    assert params["param_ExternalId"] == [body["external_id"]]

    assert _aws_onboarding(client)["external_id"] == body["external_id"]

    template = client.get(body["template_url"])
    assert template.status_code == 200
    assert template.headers["content-type"].startswith("text/yaml")
    assert (
        template.headers["content-disposition"]
        == 'attachment; filename="cloudforge-byo-aws-role.yaml"'
    )
    assert "CloudForgeDeployerRole" in template.text


def test_byo_aws_onboarding_requires_a_real_account_id(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(
        tmp_path,
        aws_verify_mode="mock",
        cfn_template_url="https://cloudforge-templates.s3.ap-southeast-2.amazonaws.com/cloudforge-byo-aws-role.yaml",
    )
    login(client, "alice")

    unset = _aws_onboarding(client)
    assert unset["cloudforge_account_id"] is None
    assert unset["account_id_auto_detected"] is False
    assert unset["quick_create_url"] is None
    assert re.fullmatch(r"cf-ext-[0-9a-f]{32}", unset["external_id"])

    typed = client.get(
        "/api/aws/onboarding?region=ap-southeast-2&account_id=227214487304"
    )
    assert typed.status_code == 200, typed.text
    payload = typed.json()
    assert payload["cloudforge_account_id"] == "227214487304"
    assert "param_CloudForgeAccountId=227214487304" in payload["quick_create_url"]
    assert payload["external_id"] == unset["external_id"]

    pasted = client.get(
        "/api/aws/onboarding?region=ap-southeast-2&account_id=2272-1448-7304"
    )
    assert pasted.status_code == 200, pasted.text
    assert pasted.json()["cloudforge_account_id"] == "227214487304"

    placeholder = client.get(
        "/api/aws/onboarding?region=ap-southeast-2&account_id=123456789012"
    )
    assert placeholder.status_code == 400
    assert "placeholder" in placeholder.json()["detail"]

    for malformed in ("12345", "12345678901a"):
        rejected = client.get(
            f"/api/aws/onboarding?region=ap-southeast-2&account_id={malformed}"
        )
        assert rejected.status_code == 400, malformed


def test_byo_aws_onboarding_ignores_environment_account_id(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(
        tmp_path,
        aws_verify_mode="mock",
        aws_account_id="227214487304",
        cfn_template_url="https://cloudforge-templates.s3.ap-southeast-2.amazonaws.com/cloudforge-byo-aws-role.yaml",
    )
    login(client, "alice")
    unset = _aws_onboarding(client)
    assert unset["cloudforge_account_id"] is None
    assert unset["quick_create_url"] is None

    typed = _aws_onboarding(client, account_id="300111222333")
    assert typed["cloudforge_account_id"] == "300111222333"
    assert typed["account_id_auto_detected"] is False
    assert "param_CloudForgeAccountId=300111222333" in typed["quick_create_url"]


def test_byo_aws_onboarding_auto_detects_host_account(
    tmp_path: Path, monkeypatch
) -> None:
    from cloudforge.control_plane.aws_identity import (
        reset_host_aws_account_id_cache,
    )

    client, _app, _db, _settings = build_client(
        tmp_path,
        aws_verify_mode="live",
        cfn_template_url="https://cloudforge-templates.s3.ap-south-1.amazonaws.com/role.yaml",
    )
    login(client, "alice")

    class _HostSts:
        def get_caller_identity(self) -> dict[str, str]:
            return {"Account": "210987654321"}

    reset_host_aws_account_id_cache()
    monkeypatch.setattr(
        "cloudforge.control_plane.aws_identity.boto3.client",
        lambda *args, **kwargs: _HostSts(),
    )
    try:
        detected = _aws_onboarding(client)
        assert detected["cloudforge_account_id"] == "210987654321"
        assert detected["account_id_auto_detected"] is True
        assert (
            "param_CloudForgeAccountId=210987654321"
            in detected["quick_create_url"]
        )

        override = _aws_onboarding(client, account_id="227214487304")
        assert override["cloudforge_account_id"] == "227214487304"
        assert override["account_id_auto_detected"] is False
        assert (
            "param_CloudForgeAccountId=227214487304"
            in override["quick_create_url"]
        )
    finally:
        reset_host_aws_account_id_cache()


def test_byo_aws_account_rejects_malformed_arn_and_region(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    external_id = "cf-ext-" + "a" * 32
    bad_arn = client.post(
        "/api/aws/accounts",
        json={
            "label": "Bad ARN",
            "role_arn": "arn:aws:iam::123:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": external_id,
        },
        headers=headers,
    )
    assert bad_arn.status_code == 422
    bad_region = client.post(
        "/api/aws/accounts",
        json={
            "label": "Bad region",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "not-a-region",
            "external_id": external_id,
        },
        headers=headers,
    )
    assert bad_region.status_code == 422


def test_byo_aws_account_assume_role_success(tmp_path: Path, monkeypatch) -> None:
    client, _app, _db, _settings = build_client(tmp_path, aws_verify_mode="live")
    headers = login(client, "alice")
    onboarding = _aws_onboarding(client)
    fake = _FakeSts()
    monkeypatch.setattr(
        "cloudforge.control_plane.aws_verifier.boto3.client",
        lambda *args, **kwargs: fake,
    )
    response = client.post(
        "/api/aws/accounts",
        json={
            "label": "Production",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding["external_id"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "verified"
    assert body["last_error"] is None
    assert body["last_verified_at"] is not None
    assert body["aws_account_id"] == "123456789012"
    accounts = client.get("/api/aws/accounts").json()
    assert len(accounts) == 1
    assert accounts[0]["id"] == body["id"]


def test_byo_aws_access_denied_is_redacted_and_can_retry(
    tmp_path: Path, monkeypatch
) -> None:
    client, _app, _db, _settings = build_client(tmp_path, aws_verify_mode="live")
    headers = login(client, "alice")
    onboarding = _aws_onboarding(client)
    error = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "not authorized"}},
        "AssumeRole",
    )
    monkeypatch.setattr(
        "cloudforge.control_plane.aws_verifier.boto3.client",
        lambda *args, **kwargs: _FakeSts(error=error),
    )
    response = client.post(
        "/api/aws/accounts",
        json={
            "label": "Denied",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding["external_id"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "error"
    assert body["last_error"] == "AWS AssumeRole failed: AccessDenied"
    assert "Traceback" not in body["last_error"]

    monkeypatch.setattr(
        "cloudforge.control_plane.aws_verifier.boto3.client",
        lambda *args, **kwargs: _FakeSts(),
    )
    verified = client.post(
        f"/api/aws/accounts/{body['id']}/verify", headers=headers
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "verified"
    assert verified.json()["last_error"] is None


def test_byo_aws_access_denied_names_a_caller_account_mismatch(
    tmp_path: Path, monkeypatch
) -> None:
    client, _app, _db, _settings = build_client(tmp_path, aws_verify_mode="live")
    headers = login(client, "alice")
    onboarding = _aws_onboarding(client)
    error = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "not authorized"}},
        "AssumeRole",
    )
    monkeypatch.setattr(
        "cloudforge.control_plane.aws_verifier.boto3.client",
        lambda *args, **kwargs: _FakeSts(account="210987654321", error=error),
    )
    response = client.post(
        "/api/aws/accounts",
        json={
            "label": "Wrong account",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding["external_id"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    message = response.json()["last_error"]
    assert "AWS AssumeRole failed: AccessDenied" in message
    assert "210987654321" in message
    assert "123456789012" in message
    assert "ExternalId" in message
    assert "ASIAFAKE" not in message
    assert "fake-secret" not in message
    assert "Traceback" not in message


def test_byo_aws_accounts_are_owner_scoped(tmp_path: Path) -> None:
    client, _app, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    alice_headers = login(client, "alice")
    onboarding = _aws_onboarding(client)
    created = client.post(
        "/api/aws/accounts",
        json={
            "label": "Alice account",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding["external_id"],
        },
        headers=alice_headers,
    )
    assert created.status_code == 201, created.text
    alice_account_id = created.json()["id"]

    client.cookies.clear()
    bob_headers = login(client, "bob")
    assert client.get("/api/aws/accounts").json() == []
    assert (
        client.post(
            f"/api/aws/accounts/{alice_account_id}/verify", headers=bob_headers
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/aws/accounts/{alice_account_id}", headers=bob_headers
        ).status_code
        == 404
    )


def test_admin_overview_counts_verified_aws_accounts(
    tmp_path: Path, monkeypatch
) -> None:
    client, _app, db, _settings = build_client(tmp_path, aws_verify_mode="live")
    headers = login(client, "alice")
    onboarding = _aws_onboarding(client)
    monkeypatch.setattr(
        "cloudforge.control_plane.aws_verifier.boto3.client",
        lambda *args, **kwargs: _FakeSts(),
    )
    created = client.post(
        "/api/aws/accounts",
        json={
            "label": "Connected",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding["external_id"],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    db.create_user("admin", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert admin_login.status_code == 200
    overview = client.get("/api/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["connected_aws_accounts"] == 1


def test_logout_invalidates_existing_access_and_refresh_tokens(
    tmp_path: Path,
) -> None:
    client, app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    access = client.cookies.get("cf_access")
    refresh = client.cookies.get("cf_refresh")
    assert access and refresh

    response = client.post("/api/auth/logout", headers=headers)
    assert response.status_code == 200, response.text

    replay = TestClient(app)
    replay.cookies.set("cf_access", access, domain="testserver", path="/")
    assert replay.get("/api/projects").status_code == 401

    stale_refresh = TestClient(app)
    stale_refresh.cookies.set("cf_refresh", refresh, domain="testserver", path="/")
    assert stale_refresh.post("/api/auth/refresh").status_code == 401


def test_admin_suspension_invalidates_existing_access_tokens(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    login(client, "alice")
    access = client.cookies.get("cf_access")
    assert access

    db.create_user("operator", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "operator", "password": PASSWORD}
    )
    assert admin_login.status_code == 200, admin_login.text
    admin_headers = {"X-CSRF-Token": client.cookies.get("cf_csrf")}
    alice = db.get_user_by_username("alice")
    assert alice is not None

    suspended = client.patch(
        f"/api/admin/users/{alice['id']}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert suspended.status_code == 200, suspended.text

    replay = TestClient(app)
    replay.cookies.set("cf_access", access, domain="testserver", path="/")
    assert replay.get("/api/projects").status_code == 401
