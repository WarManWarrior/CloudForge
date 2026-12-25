"""Project settings, service choice, deletion, password change, and admin lists."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.unit.test_step3_deploy import (
    PASSWORD,
    build_client,
    connect_aws,
    login,
    make_project,
)

NEW_PASSWORD = "a different long phrase"


def monorepo_clone(repo_url: str, destination: Path, *, pat: str | None = None) -> str:
    api = destination / "services" / "api"
    web = destination / "services" / "web"
    api.mkdir(parents=True)
    web.mkdir(parents=True)
    (api / "app.py").write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8"
    )
    (api / "requirements.txt").write_text("fastapi==0.165.1\n", encoding="utf-8")
    (web / "package.json").write_text(
        '{"dependencies": {"express": "^4.0.0"}}', encoding="utf-8"
    )
    (web / "server.js").write_text(
        "const app = require('express')();\napp.listen(4100);\n", encoding="utf-8"
    )
    return repo_url


def deploy(client: TestClient, headers: dict[str, str], project_id: str, **body: Any):
    account = connect_aws(client, headers)
    return client.post(
        f"/api/projects/{project_id}/deployments",
        json={"aws_account_id": account["id"], **body},
        headers=headers,
    )


@pytest.mark.parametrize("mode", ["dry_run", "live"])
def test_capabilities_say_whether_live_deployments_are_on(tmp_path: Path, mode: str) -> None:
    client, *_ = build_client(tmp_path, deploy_mode=mode)
    login(client, "alice")
    body = client.get("/api/capabilities").json()
    assert body["live_deployments_enabled"] is (mode == "live")


def test_multi_service_repo_needs_a_choice_before_it_deploys(tmp_path: Path) -> None:
    client, runner, _, settings = build_client(tmp_path, aws_verify_mode="mock")
    client.app.state.clone_repository = monorepo_clone
    headers = login(client, "alice")
    project = make_project(client, headers)
    assert project["support_diagnostics"]["needs_selection"] is True

    refused = deploy(client, headers, project["id"])
    assert refused.status_code == 409
    assert "Choose which service" in refused.text
    assert runner.executed == []

    url = f"/api/projects/{project['id']}"
    for bad in ("services/nope", "../other", "/etc"):
        response = client.patch(url, json={"service_path": bad}, headers=headers)
        assert response.status_code == 422, bad

    chosen = client.patch(url, json={"service_path": "services/web"}, headers=headers)
    assert chosen.status_code == 200, chosen.text
    body = chosen.json()
    assert body["framework"] == "express"
    assert body["support_diagnostics"]["service_path"] == "services/web"
    assert body["support_diagnostics"]["needs_selection"] is False
    assert body["support_diagnostics"]["port"] == 4100

    account = client.get("/api/aws/accounts").json()[0]
    created = client.post(
        f"{url}/deployments", json={"aws_account_id": account["id"]}, headers=headers
    )
    assert created.status_code == 202, created.text
    assert runner.executed[0].container_port == 4100
    assert runner.executed[0].source_dir == (
        settings.workspace_root / project["id"] / "services" / "web"
    )


def test_a_service_folder_that_links_outside_the_repo_is_refused(tmp_path: Path) -> None:
    client, runner, db, settings = build_client(tmp_path, aws_verify_mode="mock")
    client.app.state.clone_repository = monorepo_clone
    headers = login(client, "alice")
    project = make_project(client, headers)
    url = f"/api/projects/{project['id']}"
    outside = tmp_path / "outside"
    monorepo_clone("", outside)
    root = settings.workspace_root / project["id"]
    os.symlink(outside / "services" / "api", root / "services" / "linked")
    refused = client.patch(url, json={"service_path": "services/linked"}, headers=headers)
    assert refused.status_code == 422

    # The same swap after a refresh is caught when the deployment starts.
    ok = client.patch(url, json={"service_path": "services/api"}, headers=headers)
    assert ok.status_code == 200
    (root / "services" / "api").rename(root / "old-api")
    os.symlink(outside / "services" / "api", root / "services" / "api")
    assert deploy(client, headers, project["id"]).status_code == 202
    assert runner.executed == []
    assert client.get(f"{url}/deployments").json()[0]["status"] == "failed"

    # A pipeline run refuses it too, instead of analysing the linked folder.
    client.app.state.refresh_repository = lambda *_args, **_kwargs: None
    run = client.post(f"{url}/runs", headers=headers)
    assert run.status_code == 202, run.text
    finished = db.get_run(run.json()["id"], "", is_admin=True)
    assert finished is not None
    assert finished["status"] == "failed"


def test_null_clears_an_override_and_omission_keeps_it(tmp_path: Path) -> None:
    client, *_ = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    url = f"/api/projects/{make_project(client, headers)['id']}"
    rule = {"cidr": "203.0.113.0/24", "ports": [443], "protocol": "TCP"}
    body = client.patch(
        url,
        json={
            "port_override": 9000,
            "health_path_override": "/ready",
            "hostname": "api.example.com",
            "network_policy_egress_allowlist": [rule],
        },
        headers=headers,
    ).json()
    assert body["port_override"] == 9000
    assert body["network_policy_egress_allowlist"][0]["cidr"] == "203.0.113.0/24"

    body = client.patch(url, json={"environment": "dev"}, headers=headers).json()
    assert (body["port_override"], body["hostname"]) == (9000, "api.example.com")
    assert len(body["network_policy_egress_allowlist"]) == 1

    body = client.patch(
        url,
        json={
            "port_override": None,
            "health_path_override": None,
            "hostname": None,
            "network_policy_egress_allowlist": [],
        },
        headers=headers,
    ).json()
    assert body["port_override"] is None
    assert body["health_path_override"] is None
    assert body["hostname"] is None
    assert body["network_policy_egress_allowlist"] == []
    assert body["environment"] == "dev"


def test_delete_project_removes_records_and_files(tmp_path: Path) -> None:
    client, _, db, settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    project = make_project(client, headers)
    deployment = deploy(client, headers, project["id"]).json()
    other = build_other_user(client)
    url = f"/api/projects/{project['id']}"
    assert other.delete(url, headers=other.csrf).status_code == 404  # type: ignore[attr-defined]
    assert client.delete(url).status_code == 403

    folder = settings.deploy_workspace_root / deployment["id"]
    folder.mkdir(parents=True, exist_ok=True)
    assert client.delete(url, headers=headers).json() == {"status": "deleted"}
    assert client.get(url).status_code == 404
    assert db.get_deployment(deployment["id"], "", is_admin=True) is None
    assert not (settings.workspace_root / project["id"]).exists()
    assert not folder.exists()
    assert db.list_audit()[0]["action"] == "project.delete"


def build_other_user(client: TestClient) -> TestClient:
    other = TestClient(client.app)
    other.csrf = login(other, "mallory")  # type: ignore[attr-defined]
    return other


def test_delete_project_waits_for_live_resources_and_runs(tmp_path: Path) -> None:
    client, _, db, _ = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    project = make_project(client, headers)
    url = f"/api/projects/{project['id']}"
    deployment = deploy(client, headers, project["id"], mode="live").json()
    # A failed live deployment may still own AWS resources.
    for status in ("live", "failed", "applying"):
        db.update_deployment(deployment["id"], status=status)
        assert client.delete(url, headers=headers).status_code == 409, status
    db.update_deployment(deployment["id"], status="destroyed")

    run = db.create_run(
        project["id"],
        db.get_user_by_username("alice")["id"],  # type: ignore[index]
        execution_mode="calibrated_simulation",
        metric_source="simulated_samples",
    )
    assert client.delete(url, headers=headers).status_code == 409
    # A run orphaned by a restart doesn't block the delete forever.
    with db.connection() as conn:
        conn.execute(
            "UPDATE pipeline_runs SET updated_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", run["id"]),
        )
    assert client.delete(url, headers=headers).status_code == 200


def test_password_change_keeps_this_session_and_ends_the_others(tmp_path: Path) -> None:
    client, *_ = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    elsewhere = TestClient(client.app)
    signed_in = elsewhere.post(
        "/api/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert signed_in.status_code == 200

    def change(current: str, new: str) -> int:
        return client.post(
            "/api/auth/password",
            json={"current_password": current, "new_password": new},
            headers=headers,
        ).status_code

    assert change("not my password", NEW_PASSWORD) == 403
    assert change(PASSWORD, PASSWORD) == 422
    assert change(PASSWORD, "short") == 422
    assert elsewhere.get("/api/auth/me").status_code == 200

    assert change(PASSWORD, NEW_PASSWORD) == 200
    assert client.get("/api/auth/me").status_code == 200
    assert elsewhere.get("/api/auth/me").status_code == 401
    assert elsewhere.post("/api/auth/refresh").status_code == 401
    old = {"username": "alice", "password": PASSWORD}
    assert elsewhere.post("/api/auth/login", json=old).status_code == 401
    assert (
        elsewhere.post("/api/auth/login", json={**old, "password": NEW_PASSWORD}).status_code
        == 200
    )


def test_password_change_needs_a_csrf_token(tmp_path: Path) -> None:
    client, *_ = build_client(tmp_path, aws_verify_mode="mock")
    login(client, "alice")
    response = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 403


def test_admin_lists_name_the_project_owner_and_actor(tmp_path: Path) -> None:
    client, _, db, _ = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    project = make_project(client, headers)
    alice = db.get_user_by_username("alice")
    assert alice is not None
    db.create_run(
        project["id"],
        alice["id"],
        execution_mode="calibrated_simulation",
        metric_source="simulated_samples",
    )
    assert client.get("/api/admin/runs").status_code == 403
    db.update_user_role(alice["id"], "admin")
    # A role change ends the old session, so sign in again as an admin.
    signed_in = client.post(
        "/api/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert signed_in.status_code == 200
    run = client.get("/api/admin/runs").json()[0]
    assert (run["project_name"], run["owner_username"]) == ("demo-api", "alice")
    events = client.get("/api/admin/audit").json()
    assert {event["actor_username"] for event in events} == {"alice"}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("aws_region", 'us-east-1"\n}'),
        ("aws_region", "somewhere"),
        ("hostname", 'api.example.com" }'),
        ("hostname", "-api.example.com"),
        ("oidc_role_arn", 'arn:aws:iam::123456789012:role/x"'),
        ("oidc_role_arn", "arn:aws:iam::123:role/deploy"),
    ],
)
def test_values_written_into_generated_files_are_checked(
    tmp_path: Path, field: str, value: str
) -> None:
    client, *_ = build_client(tmp_path)
    headers = login(client, "alice")
    url = f"/api/projects/{make_project(client, headers)['id']}"
    assert client.patch(url, json={field: value}, headers=headers).status_code == 422
    good = {
        "aws_region": "us-gov-west-1",
        "hostname": "api.example.com",
        "oidc_role_arn": "arn:aws:iam::123456789012:role/ci/deploy",
    }
    assert client.patch(url, json=good, headers=headers).status_code == 200
