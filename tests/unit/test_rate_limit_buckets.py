"""Per-user control-plane rate-limit buckets for Sprint 11D."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloudforge.control_plane.app import create_app
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.runner import RunnerResult
from cloudforge.control_plane.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"


class FakeRunner:
    def start_run(self, request: Any) -> RunnerResult:
        return RunnerResult(status="completed", stage="complete")


class FakePR:
    def create_pull_request(self, *args: Any, **kwargs: Any) -> str:
        return "https://github.com/owner/repo/pull/1"

    def check_pull_request(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"state": "open", "checked_at": "2026-01-01T00:00:00+00:00"}


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "test",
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
        "research_ui": True,
        "auth_rate_limit": 1000,
        "chat_rate_limit": 1000,
        "project_rate_limit": 1000,
    }
    values.update(overrides)
    return Settings(**values)


def _build(tmp_path: Path, **overrides: Any):
    settings = _settings(tmp_path, **overrides)
    db = Database(settings.db_path)
    app = create_app(settings, db=db, runner_client=FakeRunner())
    app.state.pr_service = FakePR()
    return app, db


def _login(client: TestClient, username: str = "alice") -> str:
    register = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD}
    )
    assert register.status_code == 201, register.text
    response = client.post(
        "/api/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _relogin(client: TestClient, username: str = "alice") -> None:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("cf_csrf")
    assert token
    return {"X-CSRF-Token": token}


def _project_and_run(db: Database, user_id: str) -> dict[str, Any]:
    project = db.create_project(
        user_id,
        "rate-limit-project",
        "https://github.com/owner/repo",
        "fastapi",
        "ready",
        "{}",
    )
    return db.create_run(project["id"], user_id)


def test_pr_creation_bucket_returns_429_after_burst(tmp_path: Path) -> None:
    app, db = _build(tmp_path, pr_rate_limit=1, pr_rate_burst=0)
    client = TestClient(app)
    user_id = _login(client)
    run = _project_and_run(db, user_id)
    headers = _csrf(client)
    db.add_artifact(run["id"], user_id, "Dockerfile", "FROM x\n", "0" * 64, "text/plain")
    payload = {"github_pat": "p" * 20, "title": "CloudForge PR"}
    assert (
        client.post(f"/api/runs/{run['id']}/pr", json=payload, headers=headers).status_code
        == 200
    )
    response = client.post(
        f"/api/runs/{run['id']}/pr", json=payload, headers=headers
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"]
    assert response.json() == {
        "detail": "Too Many Requests",
        "code": "rate_limited",
    }


def test_simulation_bucket_returns_429(tmp_path: Path) -> None:
    app, _db = _build(
        tmp_path, simulation_rate_limit=1, simulation_rate_burst=0
    )
    client = TestClient(app)
    _login(client)
    headers = _csrf(client)
    payload = {
        "scenario": "S1",
        "app": "fastapi",
        "arm": "Arm-G-cloudforge-full",
        "seed": 1,
        "ticks": 2,
    }
    first = client.post("/api/simulations/holt", json=payload, headers=headers)
    assert first.status_code != 429
    second = client.post("/api/simulations/holt", json=payload, headers=headers)
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"


def test_run_polling_bucket_allows_normal_polling_then_limits(tmp_path: Path) -> None:
    app, db = _build(tmp_path, run_poll_rate_limit=2, run_poll_rate_burst=0)
    client = TestClient(app)
    user_id = _login(client)
    run = _project_and_run(db, user_id)
    assert client.get(f"/api/runs/{run['id']}").status_code == 200
    assert client.get(f"/api/runs/{run['id']}").status_code == 200
    limited = client.get(f"/api/runs/{run['id']}")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"]


def test_admin_authorization_runs_before_admin_bucket(tmp_path: Path) -> None:
    app, db = _build(tmp_path, admin_rate_limit=1, admin_rate_burst=0)
    client = TestClient(app)
    user_id = _login(client)
    assert client.get("/api/admin/users").status_code == 403

    db.update_user_role(user_id, "admin")
    _relogin(client)
    assert client.get("/api/admin/users").status_code == 200
    limited = client.get("/api/admin/users")
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"


def test_buckets_are_keyed_per_user(tmp_path: Path) -> None:
    app, db = _build(tmp_path, run_poll_rate_limit=1, run_poll_rate_burst=0)
    alice = TestClient(app)
    bob = TestClient(app)
    alice_id = _login(alice, "alice")
    bob_id = _login(bob, "bob")
    alice_run = _project_and_run(db, alice_id)
    bob_run = _project_and_run(db, bob_id)

    assert alice.get(f"/api/runs/{alice_run['id']}").status_code == 200
    assert alice.get(f"/api/runs/{alice_run['id']}").status_code == 429
    # Bob has his own bucket and is not throttled by Alice's traffic.
    assert bob.get(f"/api/runs/{bob_run['id']}").status_code == 200

def test_reads_do_not_use_the_login_or_project_write_buckets(tmp_path: Path) -> None:
    app, _db = _build(tmp_path, auth_rate_limit=3, project_rate_limit=1)
    client = TestClient(app)
    _login(client)
    for _ in range(5):
        assert client.get("/api/auth/me").status_code == 200
        assert client.get("/api/projects").status_code == 200

    bad = {"username": "alice", "password": "wrong password here"}
    assert client.post("/api/auth/login", json=bad).status_code == 401
    assert client.post("/api/auth/login", json=bad).status_code == 429
    headers = _csrf(client)
    assert client.post("/api/projects", json={}, headers=headers).status_code == 422
    assert client.post("/api/projects", json={}, headers=headers).status_code == 429
