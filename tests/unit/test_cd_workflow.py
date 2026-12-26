"""Generated CD workflow uses GitHub OIDC and atomic Helm rollout."""

from __future__ import annotations

import yaml

from cloudforge.compiler.iac.cd_workflow import render_cd_workflow
from cloudforge.contracts.models import CompilerConfig


def test_cd_workflow_uses_oidc_and_atomic_rollout() -> None:
    text = render_cd_workflow(
        CompilerConfig(app_name="cd-test", framework="fastapi", environment="prod"),
        "deploy/helm/cd-test",
    )
    document = yaml.safe_load(text)
    assert document["permissions"]["id-token"] == "write"
    assert document["permissions"]["contents"] == "read"
    assert set(document["jobs"]) == {"plan", "apply"}
    assert "vars.AWS_ROLE_ARN" in text
    assert "vars.TF_STATE_BUCKET" in text
    assert "vars.TF_STATE_LOCK_TABLE" in text
    assert "terraform fmt -check" in text
    assert "terraform" in text and "validate" in text
    assert "tflint" in text
    assert "checkov" in text
    assert "helm lint" in text
    assert "--atomic" in text
    assert "aws-actions/configure-aws-credentials@v6" in text


def _document() -> dict:
    return yaml.safe_load(
        render_cd_workflow(
            CompilerConfig(app_name="cd-test", framework="fastapi", environment="prod"),
            "deploy/helm/cd-test",
        )
    )


def test_merging_never_creates_billed_infrastructure() -> None:
    document = _document()
    triggers = document[True]  # YAML 1.1 reads the key `on` as a boolean.
    assert set(triggers) == {"pull_request", "workflow_dispatch"}
    assert "workflow_dispatch" in document["jobs"]["apply"]["if"]


def test_pull_request_checks_pass_without_an_aws_account() -> None:
    steps = _document()["jobs"]["plan"]["steps"]
    for step in steps:
        text = f"{step.get('run', '')} {step.get('uses', '')}"
        if "configure-aws-credentials" in text or "TF_STATE_BUCKET}" in text:
            assert "vars.AWS_ROLE_ARN != ''" in step["if"]
    checkov = next(step for step in steps if "checkov" in step.get("uses", ""))
    assert checkov["with"]["config_file"] == "infra/checkov.yaml"
