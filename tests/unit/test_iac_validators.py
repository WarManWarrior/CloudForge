"""IaC validators degrade cleanly and pass kubeconform skip kinds."""

from __future__ import annotations

from cloudforge.compiler.iac.validators import (
    validate_checkov,
    validate_helm_kubeconform,
    validate_helm_lint,
    validate_terraform_fmt,
    validate_terraform_validate,
    validate_tflint,
)
from cloudforge.compiler.validators import validate_k8s_kubeconform


def test_all_iac_validators_are_unavailable_without_binaries(monkeypatch) -> None:
    monkeypatch.delenv("CLOUDFORGE_TERRAFORM_BIN", raising=False)
    monkeypatch.setattr(
        "cloudforge.compiler.iac.validators.shutil.which", lambda _name: None
    )
    files = {"infra/main.tf": 'terraform {}\n'}
    helm = {"deploy/helm/app/Chart.yaml": "apiVersion: v2\nname: app\n"}
    for result in (
        validate_terraform_fmt(files),
        validate_terraform_validate(files),
        validate_tflint(files),
        validate_checkov(files),
        validate_helm_lint(helm),
        validate_helm_kubeconform(helm),
    ):
        assert result.status == "unavailable"
        assert "not found" in result.output


def test_terraform_fmt_checks_without_preformatting(monkeypatch) -> None:
    captured: list[list[str]] = []

    class _Proc:
        returncode = 0
        stdout = ""
        stderr = ""

    def _run(command, **kwargs):
        captured.append(command)
        return _Proc()

    monkeypatch.setattr("cloudforge.compiler.iac.validators._run", _run)
    result = validate_terraform_fmt(
        {"infra/main.tf": "terraform {}\n"}, terraform_bin="terraform"
    )
    assert result.status == "passed"
    assert len(captured) == 1
    assert captured[0][1:4] == ["fmt", "-check", "-recursive"]


def test_kubeconform_skip_kinds_are_passed(monkeypatch) -> None:
    captured: list[list[str]] = []

    class _Proc:
        returncode = 0
        stdout = "summary"
        stderr = ""

    def _run(command, **kwargs):
        captured.append(command)
        return _Proc()

    monkeypatch.setattr(
        "cloudforge.compiler.validators.shutil.which", lambda _name: "/bin/kubeconform"
    )
    monkeypatch.setattr(
        "cloudforge.compiler.validators.subprocess.run", _run
    )
    ok, _ = validate_k8s_kubeconform(
        ["apiVersion: v1\nkind: ConfigMap\n"],
        skip_kinds=["ExternalSecret", "ClusterSecretStore"],
    )
    assert ok is True
    command = captured[0]
    assert "-skip" in command
    assert command[command.index("-skip") + 1] == "ExternalSecret,ClusterSecretStore"


def test_validate_k8s_kubeconform_signature_accepts_no_skip() -> None:
    assert "skip_kinds" in validate_k8s_kubeconform.__code__.co_varnames
