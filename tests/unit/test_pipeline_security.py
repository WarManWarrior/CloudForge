"""Regression tests for deployment compiler/subprocess security hardening."""

from __future__ import annotations

from pathlib import Path

import yaml

from cloudforge.deploy.deployer import DeploymentRequest, DeploymentRunner
from cloudforge.deploy.terraform_compiler import compile_terraform_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_terraform_compiler_escapes_hcl_template_sequences_and_newlines() -> None:
    bundle = compile_terraform_bundle(
        project_name="Demo",
        project_id="project-1",
        deployment_id="deployment-1",
        aws_region="us-east-1",
        env_vars={
            "INTERPOLATION": "${aws_iam_role.execution.arn}",
            "DIRECTIVE": "%{ if true }x%{ endif }",
            "MULTILINE": "line1\nline2\tend",
        },
    )

    main = bundle.files["main.tf"]
    assert 'value = "$${aws_iam_role.execution.arn}"' in main
    assert 'value = "%%{ if true }x%%{ endif }"' in main
    assert 'value = "line1\\nline2\\tend"' in main


def test_deployment_subprocess_env_strips_cloudforge_secrets(monkeypatch) -> None:
    monkeypatch.setenv("CLOUDFORGE_JWT_SECRET", "jwt-secret")
    monkeypatch.setenv("CLOUDFORGE_RUNNER_TOKEN", "runner-secret")
    monkeypatch.setenv("CLOUDFORGE_DEPLOY_MODE", "live")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-secret")
    monkeypatch.setenv("CF_ADMISSION_TOKEN", "admission-secret")
    monkeypatch.setenv("DOCKER_HOST", "tcp://docker-socket-proxy:2375")
    request = DeploymentRequest(
        deployment_id="d",
        project_id="p",
        project_name="demo",
        aws_region="us-east-1",
    )

    env = DeploymentRunner._aws_env(
        request,
        {
            "AWS_ACCESS_KEY_ID": "temp-key",
            "AWS_SECRET_ACCESS_KEY": "temp-secret",
            "AWS_SESSION_TOKEN": "temp-token",
        },
    )

    assert env["AWS_ACCESS_KEY_ID"] == "temp-key"
    assert env["AWS_SECRET_ACCESS_KEY"] == "temp-secret"
    assert env["AWS_SESSION_TOKEN"] == "temp-token"
    assert env["AWS_REGION"] == "us-east-1"
    assert env["DOCKER_HOST"] == "tcp://docker-socket-proxy:2375"
    assert "CLOUDFORGE_JWT_SECRET" not in env
    assert "CLOUDFORGE_RUNNER_TOKEN" not in env
    assert "CLOUDFORGE_DEPLOY_MODE" not in env
    assert "GEMINI_API_KEY" not in env
    assert "CF_ADMISSION_TOKEN" not in env


def test_production_runner_defaults_to_simulation_while_proxy_blocks_exec() -> None:
    compose = yaml.safe_load(
        (REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml").read_text(
            encoding="utf-8"
        )
    )
    services = compose["services"]
    assert services["docker-socket-proxy"]["environment"]["EXEC"] == "0"
    assert services["runner"]["environment"]["CLOUDFORGE_RUNNER_MODE"] == (
        "${CLOUDFORGE_RUNNER_MODE:-simulation}"
    )
    env_example = (REPO_ROOT / "deploy" / "aws" / ".env.example").read_text(
        encoding="utf-8"
    )
    assert "CLOUDFORGE_RUNNER_MODE=simulation" in env_example
