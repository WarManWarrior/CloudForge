"""A deployment is live only once ECS says so, and never loses its resources."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from tests.unit.test_sprint9_control_plane import build_client, login, make_project

import cloudforge.deploy.deployer as deployer_module
from cloudforge.control_plane.services import (
    GitHubPRService,
    _clone_env,
    _redact_clone_output,
    pull_request_files,
)
from cloudforge.deploy.deployer import DeploymentError, DeploymentRequest, DeploymentRunner

OUTPUTS = {"ecs_cluster_name": "cloudforge-demo", "ecs_service_name": "cloudforge-demo"}


def make_request(source: Path, **overrides) -> DeploymentRequest:
    values = {
        "deployment_id": "d" * 12,
        "project_id": "p",
        "project_name": "demo",
        "aws_region": "eu-west-1",
        "mode": "live",
        "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
        "external_id": "cf-ext-" + "a" * 32,
        "source_dir": source,
        **overrides,
    }
    return DeploymentRequest(**values)


def rollout(*states: str):
    replies = [
        json.dumps(
            {
                "services": [
                    {
                        "deployments": [{"status": "PRIMARY", "rolloutState": state}],
                        "events": [{"message": "(service x) task failed ELB health checks"}],
                    }
                ]
            }
        )
        for state in states
    ]

    def run(command, **kwargs):
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        return SimpleNamespace(returncode=0, stdout=reply, stderr="", output=reply)

    return run


def test_rollout_is_waited_for(tmp_path: Path, monkeypatch) -> None:
    waits: list[float] = []
    runner = DeploymentRunner(aws_bin="aws", sleep=waits.append)
    monkeypatch.setattr(runner, "_run_command", rollout("IN_PROGRESS", "COMPLETED"))
    log: list[str] = []
    runner._wait_until_healthy(make_request(tmp_path), OUTPUTS, {}, log)
    assert log == ["ecs rollout: healthy"]
    assert len(waits) == 1


@pytest.mark.parametrize("state", ["FAILED", "IN_PROGRESS"])
def test_unhealthy_rollout_explains_itself(tmp_path: Path, monkeypatch, state) -> None:
    runner = DeploymentRunner(aws_bin="aws", sleep=lambda _seconds: None)
    monkeypatch.setattr(runner, "_run_command", rollout(state))
    with pytest.raises(DeploymentError) as excinfo:
        runner._wait_until_healthy(make_request(tmp_path), OUTPUTS, {}, [])
    assert "failed ELB health checks" in str(excinfo.value)
    assert "/ecs/cloudforge-demo" in str(excinfo.value)


@pytest.mark.parametrize("original", [None, "mine\n"])
def test_ignore_rules_apply_during_the_build_only(tmp_path: Path, monkeypatch, original) -> None:
    ignore = tmp_path / ".dockerignore"
    if original:
        ignore.write_text(original)
    seen: list[str] = []

    def run(command, **kwargs):
        if "build" in command:
            seen.append(ignore.read_text())
        return SimpleNamespace(returncode=0, stdout="", stderr="", output="")

    runner = DeploymentRunner(aws_bin="aws", docker_bin="docker")
    monkeypatch.setattr(runner, "_run_command", run)
    request = make_request(tmp_path, generated_dockerignore=".git\n.env\n")
    runner._push_image(request, "1.dkr.ecr.x.amazonaws.com/demo", {}, [], tmp_path / "D")
    assert seen == [".git\n.env\n"]
    assert (ignore.read_text() if ignore.exists() else None) == original


def test_port_mismatch_is_refused_before_aws(tmp_path: Path) -> None:
    request = make_request(
        tmp_path, container_port=9000, generated_dockerfile="FROM x\nEXPOSE 8000\n"
    )
    with pytest.raises(DeploymentError, match="listens on port 8000"):
        DeploymentRunner()._resolve_dockerfile(request, tmp_path / "ws")


def test_teardown_without_state_is_not_called_destroyed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(deployer_module, "_which", lambda _name: None)
    request = make_request(tmp_path, workspace_dir=tmp_path / "ws", had_live_resources=True)
    result = DeploymentRunner().destroy(request)
    assert result.status == "failed"
    assert "state for this deployment is missing" in (result.error or "")


def _deployment(client: TestClient, db, status: str) -> tuple[dict, dict]:
    owner = db.get_user_by_username("alice")
    project = db.list_projects(owner["id"])[0]
    account = db.create_aws_account(
        owner["id"],
        label="Prod",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        aws_account_id="123456789012",
        region="eu-west-1",
        external_id="cf-ext-" + "a" * 32,
        status="verified",
    )
    row = db.create_deployment(
        project["id"], owner["id"], account["id"], mode="live", region="eu-west-1",
        cpu=256, memory=512, desired_count=1, container_port=8000, health_check_path="/health",
    )
    db.update_deployment(row["id"], status=status)
    return row, account


def test_records_with_aws_resources_cannot_be_deleted(tmp_path: Path) -> None:
    client, _app, db, settings = build_client(tmp_path)
    headers = login(client, "alice")
    make_project(client, headers)
    row, account = _deployment(client, db, "failed")
    state = Path(settings.deploy_workspace_root) / row["id"] / "terraform.tfstate"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"resources": [{"type": "aws_lb"}]}))

    assert client.delete(f"/api/deployments/{row['id']}", headers=headers).status_code == 409
    assert client.delete(f"/api/aws/accounts/{account['id']}", headers=headers).status_code == 409

    state.write_text(json.dumps({"resources": []}))
    assert client.delete(f"/api/deployments/{row['id']}", headers=headers).status_code == 200


def test_restart_closes_interrupted_work(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    owner = db.get_user_by_username("alice")
    run = db.create_run(project["id"], owner["id"])
    row, _account = _deployment(client, db, "applying")
    with TestClient(app):
        pass
    assert db.get_run(run["id"], owner["id"])["status"] == "failed"
    updated = db.get_deployment(row["id"], owner["id"])
    assert updated["status"] == "failed"
    assert "restart" in updated["error_message"]


def test_private_repository_runs_from_the_imported_copy(tmp_path: Path) -> None:
    client, app, db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)

    def refresh(*args, **kwargs):
        raise ValueError(
            "repository refresh failed during git fetch: fatal: could not read Username for "
            "'https://github.com': terminal prompts disabled"
        )

    app.state.refresh_repository = refresh
    response = client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert response.status_code == 202, response.text
    owner = db.get_user_by_username("alice")
    events = db.list_pipeline_events(response.json()["id"], owner["id"])
    assert any("is private" in event["detail"] for event in events)


def test_runner_outage_is_named(tmp_path: Path) -> None:
    client, app, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)

    def start_run(_request):
        raise httpx.ConnectError("refused")

    app.state.runner_client = SimpleNamespace(start_run=start_run)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()
    result = client.get(f"/api/runs/{run['id']}").json()
    assert result["status"] == "failed"
    assert "runner service can't be reached" in result["startup_diagnostic"]


def test_clone_token_uses_basic_auth_and_is_redacted() -> None:
    pat = "ghp_" + "a" * 36
    value = _clone_env(pat)["GIT_CONFIG_VALUE_0"]
    token = value.removeprefix("Authorization: Basic ")
    assert base64.b64decode(token).decode() == f"x-access-token:{pat}"
    assert token not in _redact_clone_output(f"> {value}\n", pat)


@pytest.mark.parametrize("branch_exists", [False, True])
def test_pull_request_commits_the_files_first(branch_exists: bool) -> None:
    calls: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/repos/owner/repo")
        body = json.loads(request.content) if request.content else {}
        calls.append((request.method, path, body))
        if path == "":
            return httpx.Response(200, json={"default_branch": "trunk"})
        if path == "/git/ref/heads/cloudforge/run-1" and not branch_exists:
            return httpx.Response(404, json={"message": "Not Found"})
        if path.startswith("/git/ref/"):
            return httpx.Response(200, json={"object": {"sha": "parent"}})
        if path.startswith("/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": "old"}})
        if path == "/pulls":
            return httpx.Response(201, json={"html_url": "https://github.com/owner/repo/pull/1"})
        return httpx.Response(201, json={"sha": "new"})

    service = GitHubPRService(httpx.Client(transport=httpx.MockTransport(handler)))
    url = service.create_pull_request(
        "https://github.com/owner/repo", "ghp_x", title="T", body="B",
        head_branch="cloudforge/run-1", files={"Dockerfile": "FROM x\n"},
    )
    assert url.endswith("/pull/1")
    tree = next(body for _, path, body in calls if path == "/git/trees")
    assert tree["base_tree"] == "old"
    assert tree["tree"][0]["path"] == "Dockerfile"
    commit = next(body for _, path, body in calls if path == "/git/commits")
    assert commit["parents"] == ["parent"]
    assert calls[-1][2]["base"] == "trunk"
    expected = "PATCH" if branch_exists else "POST"
    assert calls[-2][0] == expected and "/git/refs" in calls[-2][1]


def test_pull_request_file_paths() -> None:
    artifacts = [
        {"name": name, "content": "x", "path": path}
        for name, path in (
            ("Dockerfile", ""),
            ("ci.yml", ""),
            ("deployment.yaml", ""),
            ("secret.yaml", ""),
            ("infra/main.tf", "infra/main.tf"),
            ("warning-1.txt", ""),
        )
    ]
    assert set(pull_request_files(artifacts, include_iac=False)) == {
        "Dockerfile",
        ".github/workflows/cloudforge-ci.yml",
        "k8s/deployment.yaml",
    }
    nested = pull_request_files(artifacts, include_iac=True, service_path="apps/api")
    assert set(nested) == {"apps/api/Dockerfile", "k8s/deployment.yaml", "infra/main.tf"}
