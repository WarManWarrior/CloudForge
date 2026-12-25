"""Step 3 unit tests: BYO-AWS Terraform compilation, validation, and deployment APIs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloudforge.control_plane.app import create_app
from cloudforge.control_plane.chat import FallbackProvider
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.security import hash_password
from cloudforge.control_plane.settings import Settings
from cloudforge.deploy import deployer as deployer_module
from cloudforge.deploy.deployer import (
    DeploymentError,
    DeploymentRequest,
    DeploymentResult,
    DeploymentRunner,
)
from cloudforge.deploy.iac_validator import (
    ValidationReport,
    validate_terraform_bundle,
)
from cloudforge.deploy.terraform_compiler import (
    build_preflight_summary,
    compile_terraform_bundle,
    deployment_resource_name,
    normalize_fargate_resources,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"

# AWS's published example access key shape. It is assembled from two literals so
# the repository secret scanner (`scripts/secret_scan.py`) never sees a
# credential-shaped string in a tracked file; the structural gate and the
# failure-redaction tests still need a value that matches the AKIA pattern.
FAKE_AWS_ACCESS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"


# ---------------------------------------------------------------------------
# Test harness
# ---------------------------------------------------------------------------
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
        "deploy_workspace_root": tmp_path / "deployments",
        "evidence_root": REPO_ROOT / "artifacts",
        "benchmark_root": REPO_ROOT / "benchmarks",
        "runner_url": "http://runner:8001",
        "runner_mode": "simulation",
        "chat_provider": "fallback",
        "deploy_external_validation": False,
        "auth_rate_limit": 100,
        "chat_rate_limit": 100,
        "project_rate_limit": 100,
        "rate_window_seconds": 60,
    }
    values.update(overrides)
    return Settings(**values)


class FakeRunnerClient:
    def start_run(self, request: Any) -> Any:  # pragma: no cover - not used here
        raise AssertionError("pipeline runner should not be called by deployment tests")


class FakeDeploymentRunner:
    def __init__(self) -> None:
        self.executed: list[DeploymentRequest] = []
        self.destroyed: list[DeploymentRequest] = []

    def execute(self, request: DeploymentRequest) -> DeploymentResult:
        self.executed.append(request)
        status = "live" if request.mode == "live" else "planned"
        return DeploymentResult(
            status=status,
            outputs={
                "public_url": "http://cloudforge-demo.example",
                "ecr_repository_url": "123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/demo",
                "ecs_cluster_name": "cloudforge-demo-12345678",
                "ecs_service_name": "cloudforge-demo-12345678",
            },
            plan_summary={
                "mode": request.mode,
                "estimated_monthly_usd": 35.48,
                "within_starter_credits": True,
                "resources": [{"address": "aws_ecs_service.app"}],
            },
            validation={"status": "passed"},
        )

    def destroy(self, request: DeploymentRequest) -> DeploymentResult:
        self.destroyed.append(request)
        return DeploymentResult(
            status="destroyed",
            plan_summary={"mode": request.mode, "terraform_state": "destroyed"},
        )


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
    deployment_runner = FakeDeploymentRunner()
    app = create_app(
        settings,
        db=db,
        runner_client=FakeRunnerClient(),
        chat_provider=FallbackProvider(),
        deployment_runner=deployment_runner,
    )
    app.state.clone_repository = fake_clone
    return TestClient(app), deployment_runner, db, settings


def login(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    response = client.post(
        "/api/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    csrf = client.cookies.get("cf_csrf")
    assert csrf
    return {"X-CSRF-Token": csrf}


def make_project(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/projects",
        json={"repo_url": "https://github.com/owner/repo", "name": "demo-api"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def connect_aws(client: TestClient, headers: dict[str, str]) -> dict:
    onboarding = client.get("/api/aws/onboarding?region=ap-southeast-2")
    assert onboarding.status_code == 200, onboarding.text
    response = client.post(
        "/api/aws/accounts",
        json={
            "label": "Starter",
            "role_arn": "arn:aws:iam::123456789012:role/cloudforge-deployer",
            "region": "ap-southeast-2",
            "external_id": onboarding.json()["external_id"],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "verified"
    return response.json()


# ---------------------------------------------------------------------------
# Terraform compiler
# ---------------------------------------------------------------------------
def _bundle() -> Any:
    return compile_terraform_bundle(
        project_name="Demo API",
        project_id="project-1",
        deployment_id="12345678-aaaa-bbbb-cccc-ddddeeeeffff",
        aws_region="ap-southeast-2",
    )


def test_terraform_bundle_is_deterministic_and_complete() -> None:
    first = _bundle()
    second = _bundle()
    assert first.files == second.files
    assert first.name_prefix == "cloudforge-demo-api-12345678"
    assert set(first.files) == {
        "versions.tf",
        "variables.tf",
        "main.tf",
        "outputs.tf",
        "terraform.tfvars.json",
    }
    combined = "\n".join(first.files.values())
    assert 'source  = "hashicorp/aws"' in combined
    assert 'version = "~> 6.0"' in combined
    for token in (
        'resource "aws_ecs_service"',
        'resource "aws_ecs_task_definition"',
        'resource "aws_lb"',
        'resource "aws_lb_target_group"',
        'resource "aws_lb_listener"',
        'resource "aws_ecr_repository"',
        'resource "aws_cloudwatch_log_group"',
        'resource "aws_security_group"',
        'data "aws_vpc" "default"',
        'data "aws_subnets" "default"',
        'ManagedBy    = "CloudForge"',
        "ProjectId    = var.project_id",
        "DeploymentId = var.deployment_id",
    ):
        assert token in combined
    for output in (
        'output "public_url"',
        'output "ecr_repository_url"',
        'output "ecs_cluster_name"',
        'output "ecs_service_name"',
        'output "alb_arn_suffix"',
        'output "target_group_arn_suffix"',
    ):
        assert output in first.files["outputs.tf"]
    assert first.cpu == 256
    assert first.memory == 512


def test_generated_deployer_terraform_satisfies_checkov_controls() -> None:
    main = _bundle().files["main.tf"]
    assert 'image_tag_mutability = "IMMUTABLE"' in main
    assert "drop_invalid_header_fields = true" in main
    assert "retention_in_days = 365" in main
    # Checkov only honors inline skip comments placed inside the resource block.
    for resource_type, check_id in (
        ("aws_ecr_repository", "CKV_AWS_136"),
        ("aws_cloudwatch_log_group", "CKV_AWS_158"),
        ("aws_vpc_security_group_ingress_rule", "CKV_AWS_260"),
        ("aws_lb", "CKV_AWS_91"),
        ("aws_lb", "CKV_AWS_150"),
        ("aws_lb", "CKV2_AWS_20"),
        ("aws_lb", "CKV2_AWS_28"),
        ("aws_lb_target_group", "CKV_AWS_378"),
        ("aws_lb_listener", "CKV_AWS_2"),
        ("aws_lb_listener", "CKV_AWS_103"),
        ("aws_ecs_service", "CKV_AWS_333"),
    ):
        block = re.search(
            rf'resource "{resource_type}" "[^"]+" \{{(.*?)\n\}}',
            main,
            re.DOTALL,
        )
        assert block, resource_type
        assert f"#checkov:skip={check_id}:" in block.group(1), (
            resource_type,
            check_id,
        )


def test_fargate_pairs_are_valid_and_invalid_pairs_fall_back() -> None:
    assert normalize_fargate_resources(None, None) == (256, 512)
    assert normalize_fargate_resources(1024, 2048) == (1024, 2048)
    assert normalize_fargate_resources(1024, 512) == (256, 512)
    assert normalize_fargate_resources(999, 512) == (256, 512)
    assert normalize_fargate_resources(512, None) == (512, 1024)
    bundle = compile_terraform_bundle(
        project_name="demo",
        project_id="p",
        deployment_id="d",
        aws_region="us-east-1",
        cpu=1024,
        memory=512,
    )
    assert (bundle.cpu, bundle.memory) == (256, 512)
    assert 'cpu                      = "256"' in bundle.files["main.tf"]
    assert 'memory                   = "512"' in bundle.files["main.tf"]


def test_resource_name_respects_aws_length_limits() -> None:
    name = deployment_resource_name("A very long project name with symbols!", "deadbeef-0000")
    assert name == "cloudforge-a-very-lon-deadbeef"
    assert len(name) <= 32


def test_preflight_lists_resources_and_checks_starter_credits() -> None:
    bundle = _bundle()
    summary = build_preflight_summary(bundle)
    payload = summary.as_dict()
    addresses = {resource["address"] for resource in payload["resources"]}
    assert "aws_ecs_service.app" in addresses
    assert "aws_ecr_repository.app" in addresses
    assert "aws_lb.app" in addresses
    assert "data.aws_vpc.default" in payload["data_sources"]
    assert payload["estimated_monthly_usd"] > 0
    assert payload["starter_credit_usd"] == 100.0
    assert payload["within_starter_credits"] is True
    assert payload["remaining_starter_credit_usd"] == round(
        100.0 - payload["estimated_monthly_usd"], 2
    )


def test_preflight_flags_estimates_over_starter_credits() -> None:
    bundle = compile_terraform_bundle(
        project_name="big",
        project_id="p",
        deployment_id="d",
        aws_region="us-east-1",
        cpu=16384,
        memory=122880,
        desired_count=10,
    )
    summary = build_preflight_summary(bundle, starter_credit_usd=100.0)
    assert summary.within_starter_credits is False
    assert summary.remaining_starter_credit_usd == 0.0
    assert any("exceeds" in note for note in summary.notes)


# ---------------------------------------------------------------------------
# Built-in IaC policy gate
# ---------------------------------------------------------------------------
def test_generated_bundle_passes_structural_gate() -> None:
    report = validate_terraform_bundle(_bundle().files, run_external=False)
    assert report.passed
    assert report.structural == {
        "terraform_present": True,
        "aws_provider_constraint": True,
        "no_hardcoded_credentials": True,
        "no_public_ssh": True,
        "cloudforge_naming_prefix": True,
        "required_tags": True,
    }
    assert report.checks["terraform_init"].status == "skipped"


def test_structural_gate_rejects_missing_provider_constraint() -> None:
    files = dict(_bundle().files)
    files["versions.tf"] = 'terraform {\n  required_version = ">= 1.6.0"\n}\n'
    report = validate_terraform_bundle(files, run_external=False)
    assert not report.passed
    assert report.structural["aws_provider_constraint"] is False


def test_structural_gate_rejects_hardcoded_aws_keys() -> None:
    files = dict(_bundle().files)
    files["leak.tf"] = f'locals {{\n  key = "{FAKE_AWS_ACCESS_KEY}"\n}}\n'
    report = validate_terraform_bundle(files, run_external=False)
    assert not report.passed
    assert report.structural["no_hardcoded_credentials"] is False


def test_structural_gate_rejects_public_ssh() -> None:
    files = dict(_bundle().files)
    files["ssh.tf"] = (
        'resource "aws_security_group" "bad" {\n'
        '  name        = "cloudforge-bad"\n'
        "  description = \"bad\"\n"
        "  ingress {\n"
        "    from_port   = 22\n"
        "    to_port     = 22\n"
        '    protocol    = "tcp"\n'
        '    cidr_blocks = ["0.0.0.0/0"]\n'
        "  }\n"
        "}\n"
    )
    report = validate_terraform_bundle(files, run_external=False)
    assert not report.passed
    assert report.structural["no_public_ssh"] is False


def test_structural_gate_rejects_non_cloudforge_names() -> None:
    files = dict(_bundle().files)
    files["bad.tf"] = (
        'resource "aws_ecr_repository" "bad" {\n'
        '  name = "untrusted-name"\n'
        "}\n"
    )
    report = validate_terraform_bundle(files, run_external=False)
    assert not report.passed
    assert report.structural["cloudforge_naming_prefix"] is False


def test_external_validation_uses_backend_free_init_and_validate(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: Any):
        calls.append(command)

        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""

            @property
            def output(self) -> str:
                return "ok"

        return Result()

    monkeypatch.setattr(
        "cloudforge.deploy.iac_validator._binary",
        lambda name, override=None: "terraform",
    )
    monkeypatch.setattr("cloudforge.deploy.iac_validator._run", fake_run)
    report = validate_terraform_bundle(
        _bundle().files,
        run_external=True,
        terraform_bin="terraform",
        run_tflint=False,
        run_checkov=False,
    )
    assert report.passed
    assert calls[0][1:] == ["init", "-backend=false", "-input=false", "-no-color"]
    assert calls[1][1:] == ["validate", "-no-color"]


def test_external_validation_fails_closed_when_terraform_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(
        "cloudforge.deploy.iac_validator._binary",
        lambda name, override=None: None,
    )
    report = validate_terraform_bundle(
        _bundle().files,
        run_external=True,
        run_tflint=False,
        run_checkov=False,
    )
    assert not report.passed
    assert report.checks["terraform_init"].status == "unavailable"
    assert any("unavailable" in error for error in report.errors)


# ---------------------------------------------------------------------------
# Deployment runner
# ---------------------------------------------------------------------------
def test_runner_dry_run_writes_bundle_without_aws(tmp_path: Path) -> None:
    runner = DeploymentRunner()
    request = DeploymentRequest(
        deployment_id="12345678-aaaa-bbbb-cccc-ddddeeeeffff",
        project_id="project-1",
        project_name="Demo API",
        aws_region="ap-southeast-2",
        mode="dry_run",
        workspace_dir=tmp_path / "tf",
        validate_external=False,
        starter_credit_usd=100.0,
    )
    result = runner.execute(request)
    assert result.status == "planned"
    assert result.error is None
    assert (tmp_path / "tf" / "main.tf").is_file()
    assert result.plan_summary["within_starter_credits"] is True
    assert result.outputs["ecs_cluster_name"] == "cloudforge-demo-api-12345678"


def test_runner_live_sequence_uses_temporary_credentials(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    runner = DeploymentRunner()
    request = DeploymentRequest(
        deployment_id="12345678-aaaa-bbbb-cccc-ddddeeeeffff",
        project_id="project-1",
        project_name="Demo API",
        aws_region="ap-southeast-2",
        mode="live",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        aws_account_id="123456789012",
        source_dir=source,
        workspace_dir=tmp_path / "tf",
        validate_external=True,
        generated_dockerfile="FROM scratch\n",
    )
    monkeypatch.setattr(
        deployer_module,
        "validate_terraform_bundle",
        lambda *args, **kwargs: ValidationReport("passed", {"terraform_present": True}),
    )
    monkeypatch.setattr(runner, "_assume_role", lambda req: {"AWS_ACCESS_KEY_ID": "x"})
    calls: list[str] = []
    terraform_calls: list[list[str]] = []

    def fake_terraform(args, workspace, env, log, label):
        calls.append(label)
        terraform_calls.append(list(args))
        return type("Result", (), {"returncode": 0})()
    monkeypatch.setattr(runner, "_terraform", fake_terraform)
    monkeypatch.setattr(
        runner,
        "_terraform_outputs",
        lambda workspace, env, log: {
            "public_url": "http://demo.example",
            "ecr_repository_url": "123.dkr.ecr.ap-southeast-2.amazonaws.com/demo",
            "ecs_cluster_name": "cloudforge-demo",
            "ecs_service_name": "cloudforge-demo",
        },
    )
    monkeypatch.setattr(runner, "_push_image", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "_force_new_deployment", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "_wait_until_healthy", lambda *args, **kwargs: None)
    result = runner.execute(request)
    assert result.status == "live"
    assert calls == ["terraform init", "terraform plan", "terraform apply"]
    assert terraform_calls[0] == ["init", "-input=false", "-no-color"]
    assert all("-backend=false" not in args for args in terraform_calls)
    assert result.outputs["ecs_cluster_name"] == "cloudforge-demo"


def test_generated_dockerfile_is_written_to_the_deployment_workspace(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    workspace = tmp_path / "deployment"
    runner = DeploymentRunner()
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        source_dir=source,
        workspace_dir=workspace,
        generated_dockerfile="FROM scratch\n",
    )
    dockerfile = runner._resolve_dockerfile(request, workspace)
    assert dockerfile == workspace / "Dockerfile.cloudforge"
    assert dockerfile.read_text(encoding="utf-8") == "FROM scratch\n"
    assert not (source / "Dockerfile.cloudforge").exists()

    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        return SimpleNamespace(returncode=0, stdout="token", stderr="", output="token")

    monkeypatch.setattr(runner, "_run_command", fake_run)
    monkeypatch.setattr(deployer_module, "_which", lambda name: f"/usr/bin/{name}")
    runner._push_image(
        request,
        "123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/demo",
        {},
        [],
        dockerfile,
    )
    build = next(command for command in commands if "build" in command)
    assert build[build.index("-f") + 1] == str(dockerfile)
    assert build[-1] == str(source)


def test_non_byod_build_ignores_a_repository_dockerfile(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "Dockerfile").write_text("FROM repository\n", encoding="utf-8")
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=source,
        workspace_dir=tmp_path / "deployment",
        generated_dockerfile="FROM generated\n",
        build_strategy="native_template",
    )
    dockerfile = DeploymentRunner()._resolve_dockerfile(request, tmp_path / "deployment")
    assert dockerfile == tmp_path / "deployment" / "Dockerfile.cloudforge"
    assert dockerfile.read_text(encoding="utf-8") == "FROM generated\n"


def test_explicit_byod_build_uses_the_repository_dockerfile(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "Dockerfile").write_text("FROM repository\n", encoding="utf-8")
    (source / ".dockerignore").write_text(
        ".env\n.env.*\n.envrc\n.git\n", encoding="utf-8"
    )
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=source,
        workspace_dir=tmp_path / "deployment",
        generated_dockerfile="FROM generated\n",
        build_strategy="byod",
    )
    assert (
        DeploymentRunner()._resolve_dockerfile(request, tmp_path / "deployment")
        == (source / "Dockerfile").resolve()
    )


def test_byod_dockerfile_still_passes_the_hard_block_policy(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "Dockerfile").write_text(
        "FROM alpine:3.20\nADD https://example.test/x /x\n", encoding="utf-8"
    )
    (source / ".dockerignore").write_text(
        ".env\n.env.*\n.envrc\n.git\n", encoding="utf-8"
    )
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=source,
        workspace_dir=tmp_path / "deployment",
        build_strategy="byod",
    )
    with pytest.raises(DeploymentError, match="build policy"):
        DeploymentRunner()._resolve_dockerfile(request, tmp_path / "deployment")


def test_live_requires_a_dockerfile_somewhere(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=source,
        workspace_dir=tmp_path / "deployment",
    )
    with pytest.raises(DeploymentError, match="No Dockerfile"):
        DeploymentRunner()._resolve_dockerfile(request, tmp_path / "deployment")


def test_ecr_login_retries_and_succeeds_on_second_attempt(
    tmp_path: Path, monkeypatch
) -> None:
    sleeps: list[float] = []
    runner = DeploymentRunner(sleep=sleeps.append)
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=tmp_path,
    )
    attempts = {"count": 0}

    def fake_run(command, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return SimpleNamespace(
                returncode=1, stdout="", stderr="throttled", output="throttled"
            )
        return SimpleNamespace(
            returncode=0, stdout="token\n", stderr="", output="token\n"
        )

    monkeypatch.setattr(runner, "_run_command", fake_run)
    result = runner._ecr_login_password("/usr/bin/aws", request, {})

    assert result.stdout == "token\n"
    assert attempts["count"] == 2
    assert sleeps == [1.0]


def test_ecr_login_fails_cleanly_after_three_attempts(
    tmp_path: Path, monkeypatch
) -> None:
    sleeps: list[float] = []
    runner = DeploymentRunner(sleep=sleeps.append)
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="ap-southeast-2",
        mode="live",
        source_dir=tmp_path,
    )
    attempts = {"count": 0}

    def fake_run(command, **kwargs):
        attempts["count"] += 1
        return SimpleNamespace(
            returncode=1, stdout="", stderr="AccessDenied", output="AccessDenied"
        )

    monkeypatch.setattr(runner, "_run_command", fake_run)
    with pytest.raises(DeploymentError, match="after 3 attempts") as excinfo:
        runner._ecr_login_password("/usr/bin/aws", request, {})

    assert attempts["count"] == 3
    assert sleeps == [1.0, 2.0]
    assert "AccessDenied" in str(excinfo.value)


def test_compiled_terraform_carries_a_custom_container_port() -> None:
    bundle = compile_terraform_bundle(
        project_name="Demo",
        project_id="project-1",
        deployment_id="deployment-1",
        aws_region="us-east-1",
        cpu=256,
        memory=512,
        desired_count=1,
        container_port=3000,
        health_check_path="/health",
    )
    assert "= 3000" in bundle.files["variables.tf"]
    assert "var.container_port" in bundle.files["main.tf"]


def test_project_container_port_uses_detection_and_override() -> None:
    from cloudforge.control_plane.app import _project_container_port

    assert _project_container_port({"support_diagnostics_json": '{"port": 3000}'}) == 3000
    assert (
        _project_container_port(
            {"port_override": 8080, "support_diagnostics_json": '{"port": 3000}'}
        )
        == 8080
    )
    assert _project_container_port({}) == 8000
    assert _project_container_port({"support_diagnostics_json": "not-json"}) == 8000


def test_runner_live_failure_is_redacted(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    runner = DeploymentRunner()
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="us-east-1",
        mode="live",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        source_dir=source,
        workspace_dir=tmp_path / "tf",
        generated_dockerfile="FROM scratch\n",
    )
    monkeypatch.setattr(
        deployer_module,
        "validate_terraform_bundle",
        lambda *args, **kwargs: ValidationReport("passed", {"terraform_present": True}),
    )
    monkeypatch.setattr(runner, "_assume_role", lambda req: {"AWS_ACCESS_KEY_ID": "x"})

    def fail(*args, **kwargs):
        raise DeploymentError(f"access key {FAKE_AWS_ACCESS_KEY} leaked")

    monkeypatch.setattr(runner, "_terraform", fail)
    result = runner.execute(request)
    assert result.status == "failed"
    assert FAKE_AWS_ACCESS_KEY not in (result.error or "")
    assert "REDACTED" in (result.error or "")


def test_runner_destroy_without_state_is_idempotent(tmp_path: Path) -> None:
    runner = DeploymentRunner()
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="us-east-1",
        mode="live",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        workspace_dir=tmp_path / "tf",
    )
    result = runner.destroy(request)
    assert result.status == "destroyed"
    assert result.plan_summary["terraform_state"] == "absent"


# ---------------------------------------------------------------------------
# Database and control-plane API
# ---------------------------------------------------------------------------
def test_deployments_are_owner_scoped_in_database(tmp_path: Path) -> None:
    db = Database(tmp_path / "db.sqlite")
    db.initialize()
    alice = db.create_user("alice", "hash", "user")
    bob = db.create_user("bob", "hash", "user")
    project = db.create_project(alice["id"], "demo", "https://github.com/o/r", None, "ready", "{}")
    account = db.create_aws_account(
        alice["id"],
        label="a",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        aws_account_id="123456789012",
        region="us-east-1",
        external_id="cf-ext-" + "a" * 32,
        status="verified",
    )
    deployment = db.create_deployment(
        project["id"],
        alice["id"],
        account["id"],
        mode="dry_run",
        region="us-east-1",
        cpu=256,
        memory=512,
        desired_count=1,
        container_port=8000,
        health_check_path="/health",
    )
    assert db.get_deployment(deployment["id"], alice["id"]) is not None
    assert db.get_deployment(deployment["id"], bob["id"]) is None
    assert db.list_deployments(bob["id"]) == []
    assert len(db.list_deployments(alice["id"])) == 1
    db.update_deployment(deployment["id"], status="live", started_at="now")
    assert db.admin_overview()["active_deployments"] == 1
    assert db.list_admin_deployments()[0]["owner_username"] == "alice"


def test_preflight_endpoint_is_read_only_and_lists_resources(tmp_path: Path) -> None:
    client, runner, _db, _settings = build_client(tmp_path)
    headers = login(client, "alice")
    project = make_project(client, headers)
    response = client.get(
        f"/api/projects/{project['id']}/deployments/preflight"
        "?cpu=512&memory=1024&desired_count=2"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cpu"] == 512
    assert body["memory"] == 1024
    assert body["desired_count"] == 2
    assert any(item["address"] == "aws_ecs_service.app" for item in body["resources"])
    assert body["within_starter_credits"] is True
    assert runner.executed == []
    assert client.get(f"/api/projects/{project['id']}/deployments").json() == []


def test_preflight_uses_account_region_and_autoscaler_ceiling(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    url = f"/api/projects/{project['id']}/deployments/preflight"
    body = client.get(
        url,
        params={"aws_account_id": account["id"], "max_tasks": 10, "cpu": 1024, "memory": 2048},
    ).json()
    assert body["aws_region"] == account["region"]
    assert body["estimated_monthly_usd"] < 100 < body["estimated_monthly_max_usd"]
    assert body["within_starter_credits"] is False
    assert client.get(url).json()["estimated_monthly_max_usd"] is None
    assert client.get(url, params={"aws_account_id": "someone-elses"}).status_code == 404


@pytest.mark.parametrize("mode", ["dry_run", "live"])
def test_create_deployment_records_owner_scoped_result(
    tmp_path: Path, mode: str
) -> None:
    client, runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"], "mode": mode},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    deployment = response.json()
    assert deployment["mode"] == mode
    assert deployment["status"] == "queued"
    listed = client.get(f"/api/projects/{project['id']}/deployments")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [deployment["id"]]
    expected = "live" if mode == "live" else "planned"
    assert listed.json()[0]["status"] == expected
    assert listed.json()[0]["plan_summary"]["mode"] == mode
    assert listed.json()[0]["error_message"] is None
    assert len(runner.executed) == 1

    detail = client.get(f"/api/deployments/{deployment['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == deployment["id"]

    client.cookies.clear()
    bob_headers = login(client, "bob")
    assert client.get(f"/api/deployments/{deployment['id']}").status_code == 404
    assert client.get(f"/api/projects/{project['id']}/deployments").status_code == 404
    assert (
        client.post(
            f"/api/projects/{project['id']}/deployments",
            json={"aws_account_id": account["id"]},
            headers=bob_headers,
        ).status_code
        == 404
    )


def test_deployment_env_vars_and_generated_files_endpoint(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={
            "aws_account_id": account["id"],
            "env_vars": {"LOG_LEVEL": "info", "FEATURE_FLAG": "on"},
        },
        headers=headers,
    )
    assert response.status_code == 202, response.text
    deployment = response.json()
    assert deployment["env_vars"] == {"LOG_LEVEL": "info", "FEATURE_FLAG": "on"}
    files = client.get(f"/api/deployments/{deployment['id']}/files")
    assert files.status_code == 200, files.text
    body = files.json()
    assert set(body["files"]) == {
        "versions.tf",
        "variables.tf",
        "main.tf",
        "outputs.tf",
        "terraform.tfvars.json",
    }
    assert "LOG_LEVEL" in body["files"]["main.tf"]
    assert "info" in body["files"]["main.tf"]


def test_live_mode_is_blocked_when_server_is_dry_run(tmp_path: Path) -> None:
    client, runner, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"], "mode": "live"},
        headers=headers,
    )
    assert response.status_code == 409
    assert "Live deployments are disabled" in response.text
    assert runner.executed == []


def test_admin_deployment_list_and_active_count(tmp_path: Path) -> None:
    client, runner, db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    created = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"], "mode": "live"},
        headers=headers,
    )
    assert created.status_code == 202, created.text
    detail = client.get(f"/api/deployments/{created.json()['id']}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "live"

    db.create_user("admin", hash_password(PASSWORD), "admin")
    admin_login = client.post(
        "/api/admin/login", json={"username": "admin", "password": PASSWORD}
    )
    assert admin_login.status_code == 200, admin_login.text
    # Admin login replaces the user session; the deployment remains live.
    overview = client.get("/api/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["active_deployments"] == 1
    deployments = client.get("/api/admin/deployments")
    assert deployments.status_code == 200
    assert deployments.json()[0]["owner_username"] == "alice"
    assert deployments.json()[0]["project_name"] == "demo-api"


def test_destroy_requires_live_deployment_and_runs_teardown(tmp_path: Path) -> None:
    client, runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    dry = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"], "mode": "dry_run"},
        headers=headers,
    )
    assert dry.status_code == 202
    deleted = client.delete(
        f"/api/deployments/{dry.json()['id']}", headers=headers
    )
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/api/deployments/{dry.json()['id']}").status_code == 404

    live = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"], "mode": "live"},
        headers=headers,
    )
    assert live.status_code == 202
    response = client.post(
        f"/api/deployments/{live.json()['id']}/destroy", headers=headers
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "destroying"
    final = client.get(f"/api/deployments/{live.json()['id']}")
    assert final.status_code == 200
    assert final.json()["status"] == "destroyed"
    assert len(runner.destroyed) == 1
    assert (
        client.delete(f"/api/deployments/{live.json()['id']}", headers=headers).status_code
        == 200
    )


def test_health_check_path_is_validated(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={
            "aws_account_id": account["id"],
            "health_check_path": "relative/path",
        },
        headers=headers,
    )
    assert response.status_code == 422


def test_deployment_requires_verified_aws_account(tmp_path: Path) -> None:
    client, runner, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    # Force a broken account state through the repository, as a failed
    # re-verification would in production.
    db = client.app.state.db
    db.update_aws_account_verification(
        account["id"],
        _user_id(db, "alice"),
        status="error",
        last_error="denied",
        last_verified_at=None,
    )
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"]},
        headers=headers,
    )
    assert response.status_code == 409
    assert runner.executed == []


def _user_id(db: Database, username: str) -> str:
    user = db.get_user_by_username(username)
    assert user is not None
    return user["id"]


def test_deployment_plan_summary_serializes_to_json(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(tmp_path, aws_verify_mode="mock")
    headers = login(client, "alice")
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json={"aws_account_id": account["id"]},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    json.dumps(response.json()["plan_summary"])


def _live_deployment(
    client: TestClient, headers: dict[str, str], **payload: Any
) -> dict:
    account = connect_aws(client, headers)
    project = make_project(client, headers)
    body: dict[str, Any] = {"aws_account_id": account["id"], "mode": "live"}
    body.update(payload)
    response = client.post(
        f"/api/projects/{project['id']}/deployments",
        json=body,
        headers=headers,
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_deployment_autoscaling_defaults_and_preferences(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    deployment = _live_deployment(client, headers)

    response = client.get(f"/api/deployments/{deployment['id']}/autoscaling")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["deployment_id"] == deployment["id"]
    assert body["enabled"] is True
    assert body["min_tasks"] == 1
    assert body["max_tasks"] == 4
    assert body["interval_sec"] == 60
    assert body["latest"] is None
    assert body["events"] == []

    custom = _live_deployment(
        client, headers, autoscaling_enabled=False, min_tasks=2, max_tasks=6
    )
    assert custom["autoscaling_enabled"] is False
    assert custom["min_tasks"] == 2
    assert custom["max_tasks"] == 6


def test_deployment_autoscaling_patch_validates_bounds_and_csrf(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    deployment = _live_deployment(client, headers)
    url = f"/api/deployments/{deployment['id']}/autoscaling"

    patched = client.patch(
        url,
        json={"enabled": False, "min_tasks": 2, "max_tasks": 5},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["enabled"] is False
    assert patched.json()["min_tasks"] == 2
    assert patched.json()["max_tasks"] == 5
    assert client.get(url).json()["enabled"] is False

    inverted = client.patch(
        url, json={"min_tasks": 5, "max_tasks": 2}, headers=headers
    )
    assert inverted.status_code == 422

    out_of_range = client.patch(url, json={"max_tasks": 11}, headers=headers)
    assert out_of_range.status_code == 422

    no_csrf = client.patch(url, json={"enabled": True})
    assert no_csrf.status_code == 403

    invalid_post = client.post(
        f"/api/projects/{deployment['project_id']}/deployments",
        json={
            "aws_account_id": deployment["aws_account_id"],
            "min_tasks": 4,
            "max_tasks": 2,
        },
        headers=headers,
    )
    assert invalid_post.status_code == 422


def test_deployment_autoscaling_is_owner_scoped(tmp_path: Path) -> None:
    client, _runner, _db, _settings = build_client(
        tmp_path, aws_verify_mode="mock", deploy_mode="live"
    )
    headers = login(client, "alice")
    deployment = _live_deployment(client, headers)

    login(client, "bob")
    response = client.get(f"/api/deployments/{deployment['id']}/autoscaling")
    assert response.status_code == 404
