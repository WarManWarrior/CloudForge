"""An outdated role, a Terraform refusal and a pull request each explain themselves."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from botocore.exceptions import ClientError
from tests.unit import test_sprint9_control_plane as control_plane
from tests.unit.test_step3_deploy import build_client, connect_aws, login, make_project

from cloudforge.control_plane import aws_verifier
from cloudforge.control_plane.aws_verifier import OUTDATED_ROLE, AwsConnectionVerifier
from cloudforge.control_plane.db import utcnow_iso
from cloudforge.control_plane.services import GitHubPRService, _git_blob_sha
from cloudforge.deploy.deployer import (
    DeploymentRequest,
    DeploymentRunner,
    terraform_failure,
)

REPO = "https://github.com/owner/repo"
ROLE = "arn:aws:iam::111122223333:role/CloudForgeDeployerRole"


class FakeAws:
    """Answers each boto3 call, with the error code given for that call."""

    def __init__(self, errors: dict[str, str]) -> None:
        self.errors = errors

    def __call__(self, service: str, **_: Any) -> FakeAws:
        return self

    def __getattr__(self, name: str) -> Any:
        def call(**_: Any) -> dict[str, Any]:
            if name in self.errors:
                raise ClientError({"Error": {"Code": self.errors[name]}}, name)
            return {
                "Account": "111122223333",
                "Credentials": {
                    "AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "c"
                },
            }

        return call


def verify(monkeypatch: pytest.MonkeyPatch, errors: dict[str, str]) -> tuple[bool, str | None]:
    monkeypatch.setattr(aws_verifier.boto3, "client", FakeAws(errors))
    return AwsConnectionVerifier().verify(ROLE, "x" * 32, "ap-south-1")


def test_current_role_passes_when_probes_only_find_nothing(monkeypatch) -> None:
    assert verify(monkeypatch, {
        "describe_task_definition": "ClientException",
        "list_tags_for_resource": "RepositoryNotFoundException",
    }) == (True, None)


def test_outdated_role_is_not_verified_and_names_what_is_missing(monkeypatch) -> None:
    ok, error = verify(monkeypatch, {
        "describe_log_groups": "AccessDeniedException",
        "describe_task_definition": "AccessDeniedException",
        "list_tags_for_resource": "RepositoryNotFoundException",
    })
    assert not ok
    assert error.startswith(OUTDATED_ROLE)
    assert "logs:DescribeLogGroups, ecs:DescribeTaskDefinition." in error


def test_deploy_stops_before_terraform_when_the_role_is_outdated(
    tmp_path: Path, monkeypatch
) -> None:
    client, runner, *_ = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    project = make_project(client, headers)
    account = connect_aws(client, headers)
    monkeypatch.setattr(
        AwsConnectionVerifier, "verify", lambda *a, **k: (False, f"{OUTDATED_ROLE}.")
    )
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"]},
        headers=headers,
    )
    assert response.status_code == 409
    assert OUTDATED_ROLE in response.text
    assert runner.executed == []
    saved = client.get("/api/aws/accounts").json()[0]
    assert (saved["status"], saved["needs_update"]) == ("error", True)


def test_terraform_refusal_reads_as_one_sentence_then_the_full_errors() -> None:
    output = (
        "aws_ecr_repository.app: Creating...\n"
        "Error: reading log groups: User: x is not authorized to perform: "
        "logs:DescribeLogGroups on resource: y\n"
        "Error: creating load balancer: not authorized to perform: "
        "iam:CreateServiceLinkedRole on resource: z\n"
    )
    summary, detail = terraform_failure("terraform apply", output).split("\n\n", 1)
    assert "logs:DescribeLogGroups, iam:CreateServiceLinkedRole" in summary
    assert "CloudFormation stack" in summary
    assert detail.startswith("Error: reading log groups")
    assert terraform_failure("terraform apply", "Error: quota").startswith(
        "terraform apply failed.\n\nError: quota"
    )


FILES = {"Dockerfile": "FROM python\n", "infra/main.tf": "# é\n", ".dockerignore": ".env\n"}


def github(pull: dict[str, Any] | None, tree: dict[str, str], **extra: Any) -> GitHubPRService:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        path = request.url.path
        if path.endswith("/pulls"):
            return httpx.Response(200, json=[pull] if pull else [])
        if "/pulls/" in path:
            return httpx.Response(200, json=pull)
        handler.ref = path.rsplit("/", 1)[-1]
        items = [{"path": p, "sha": _git_blob_sha(c)} for p, c in tree.items()]
        return httpx.Response(200, json={"tree": items, "truncated": False, **extra})

    service = GitHubPRService(httpx.Client(transport=httpx.MockTransport(handler)))
    service.handler = handler
    return service


def pull(**changes: Any) -> dict[str, Any]:
    return {
        "number": 7, "html_url": f"{REPO}/pull/7", "state": "open", "merged_at": None,
        "base": {"ref": "main"}, "head": {"sha": "abc"}, **changes,
    }


def check(service: GitHubPRService) -> dict[str, Any]:
    return service.check_pull_request(REPO, head_branch="cloudforge/run-1", files=FILES)


def test_git_blob_sha_is_the_id_git_uses() -> None:
    assert _git_blob_sha("hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_open_pull_request_is_compared_on_its_own_branch() -> None:
    service = github(pull(), {"Dockerfile": "FROM node\n", "infra/main.tf": "# é\n"})
    record = check(service)
    assert record["state"] == "open"
    assert record["missing"] == [".dockerignore"]
    assert record["changed"] == ["Dockerfile"]
    assert service.handler.ref == "abc"


def test_merged_pull_request_is_compared_on_the_target_branch() -> None:
    service = github(pull(state="closed", merged_at="2026-01-01"), FILES)
    record = check(service)
    assert (record["state"], record["missing"], record["changed"]) == ("merged", [], [])
    assert service.handler.ref == "main"


def test_closed_missing_and_unreadable_pull_requests() -> None:
    assert check(github(pull(state="closed"), {}))["state"] == "closed"
    none = check(github(None, {"Dockerfile": "FROM python\n"}))
    assert (none["state"], none["missing"]) == ("none", [".dockerignore", "infra/main.tf"])
    assert "too large" in check(github(pull(), {}, truncated=True))["note"]
    denied = httpx.MockTransport(lambda _: httpx.Response(404, json={"message": "Not Found"}))
    record = check(GitHubPRService(httpx.Client(transport=denied)))
    assert record["state"] == "unknown"
    assert "private" in record["note"]


def test_run_remembers_its_pull_request_and_limits_github_calls(tmp_path: Path) -> None:
    client, app, db, _ = control_plane.build_client(tmp_path)
    headers = control_plane.login(client, "alice")
    project = control_plane.make_project(client, headers)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()
    url = f"/api/runs/{run['id']}/pr"
    assert run["pull_request"] is None

    created = client.post(
        url, json={"github_pat": "ghp_x", "title": "Add files"}, headers=headers
    )
    assert created.status_code == 200, created.text
    assert created.json()["pull_request"]["state"] == "open"
    runs = client.get(f"/api/projects/{project['id']}/runs").json()
    assert runs[0]["pull_request"]["url"].endswith("/pull/1")

    checks = app.state.pr_service.checks
    assert client.get(url).json()["state"] == "open"
    assert app.state.pr_service.checks == checks + 1  # the fake's answer is a year old

    fresh = {**created.json()["pull_request"], "checked_at": utcnow_iso()}
    db.set_run_pull_request(run["id"], fresh)
    client.get(url, params={"refresh": True})
    assert app.state.pr_service.checks == checks + 1

    control_plane.login(client, "bob")
    assert client.get(url).status_code == 404


def test_each_run_updates_the_same_chart_folder(tmp_path: Path) -> None:
    client, app, *_ = control_plane.build_client(tmp_path)
    names: list[str | None] = []
    original = app.state.runner_client.start_run
    app.state.runner_client.start_run = lambda request: (
        names.append(request.app_name), original(request)
    )[1]
    headers = control_plane.login(client, "alice")
    project = control_plane.make_project(client, headers, name="My Test Repo")
    for _ in range(2):
        client.post(f"/api/projects/{project['id']}/runs", headers=headers)
    assert names == ["my-test-repo", "my-test-repo"]


@pytest.mark.parametrize("mode", ["phase1_only", "phase1_validation_only"])
def test_progress_of_an_unmeasured_run_is_accepted(tmp_path: Path, mode: str) -> None:
    client, _, _, settings = control_plane.build_client(tmp_path)
    headers = control_plane.login(client, "alice")
    project = control_plane.make_project(client, headers)
    run = client.post(f"/api/projects/{project['id']}/runs", headers=headers).json()
    response = client.post(
        f"/internal/runs/{run['id']}/events",
        json={"stage": "stage1", "status": "started", "execution_mode": mode,
              "metric_source": "not_measured"},
        headers={settings.runner_token_header: settings.runner_token_value()},
    )
    assert response.status_code == 202, response.text


@pytest.mark.parametrize("step", ["execute", "destroy"])
def test_terraform_downloads_go_but_the_state_stays(tmp_path: Path, step: str) -> None:
    provider = tmp_path / ".terraform" / "providers" / "aws"
    provider.mkdir(parents=True)
    (tmp_path / "terraform.tfstate").write_text("{}", encoding="utf-8")
    request = DeploymentRequest(
        deployment_id="12345678-aaaa", project_id="p", project_name="demo",
        aws_region="us-east-1", mode="dry_run", workspace_dir=tmp_path,
        validate_external=False,
    )
    getattr(DeploymentRunner(), step)(request)
    assert not (tmp_path / ".terraform").exists()
    assert (tmp_path / "terraform.tfstate").read_text(encoding="utf-8") == "{}"
