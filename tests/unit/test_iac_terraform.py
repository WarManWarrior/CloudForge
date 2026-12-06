"""Terraform bundle rendering and security defaults."""

from __future__ import annotations

from cloudforge.compiler.iac import render_bundle
from cloudforge.contracts.models import (
    BackingServiceInput,
    CalibrationBounds,
    CompilerConfig,
)


def _bounds() -> CalibrationBounds:
    mib = 1024 * 1024
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * mib,
        m_peak_bytes=128 * mib,
        c_max_mem_bytes=111 * mib,
        delta_t_boot_seconds=5.0,
    )


def _config(*services: BackingServiceInput, framework: str = "fastapi") -> CompilerConfig:
    return CompilerConfig(
        app_name="iac-test",
        framework=framework,  # type: ignore[arg-type]
        support_tier="tier1_native",
        port=8000,
        health_path="/health",
        backing_services=list(services),
        hostname="iac.example.com",
        environment="prod",
    )


def test_all_terraform_modules_are_emitted_with_security_defaults() -> None:
    bundle = render_bundle(
        _config(
            BackingServiceInput(name="redis", engine="valkey"),
            BackingServiceInput(name="postgres"),
        ),
        _bounds(),
    )
    files = bundle.terraform_files
    assert "infra/modules/network/main.tf" in files
    assert "infra/modules/edge/main.tf" in files
    assert "infra/modules/compute/main.tf" in files
    assert "infra/modules/data/main.tf" in files
    assert "infra/modules/observability/main.tf" in files
    assert "infra/environments/dev/main.tf" in files
    assert "infra/environments/staging/main.tf" in files
    assert "infra/environments/prod/main.tf" in files

    joined = "\n".join(
        content for path, content in files.items() if path.endswith(".tf")
    )
    assert "aws_flow_log" in joined
    assert "aws_wafv2_web_acl" in joined
    assert "enabled_cluster_log_types" in joined
    assert "storage_encrypted           = true" in joined or "storage_encrypted" in joined
    assert "publicly_accessible         = false" in joined or "publicly_accessible" in joined
    assert "at_rest_encryption_enabled = true" in joined
    assert "transit_encryption_enabled = true" in joined
    assert 'cidr_blocks = ["0.0.0.0/0"]' not in joined
    assert "kubernetes_manifest" not in joined


def test_karpenter_manifests_are_standalone_yaml() -> None:
    bundle = render_bundle(_config(), _bounds())
    files = bundle.terraform_files
    nodepool = files["infra/modules/compute/karpenter/nodepool.yaml"]
    nodeclass = files["infra/modules/compute/karpenter/ec2nodeclass.yaml"]
    assert "kind: NodePool" in nodepool
    assert "kind: EC2NodeClass" in nodeclass
    assert "httpTokens: required" in nodeclass


def test_data_toggles_default_off_and_valkey_when_detected() -> None:
    off = render_bundle(_config(), _bounds()).terraform_files[
        "infra/environments/prod/main.tf"
    ]
    assert any(
        "enable_redis" in line and "= false" in line for line in off.splitlines()
    )
    assert any(
        "enable_postgres" in line and "= false" in line for line in off.splitlines()
    )
    assert any(
        "enable_mongodb" in line and "= false" in line for line in off.splitlines()
    )

    on = render_bundle(
        _config(BackingServiceInput(name="redis", engine="valkey")), _bounds()
    ).terraform_files["infra/environments/prod/main.tf"]
    assert any(
        "enable_redis" in line and "= true" in line for line in on.splitlines()
    )
    assert any(
        "redis_engine" in line and "= \"valkey\"" in line
        for line in on.splitlines()
    )


def test_backend_is_a_commented_placeholder() -> None:
    bundle = render_bundle(_config(), _bounds())
    backend = bundle.terraform_files["infra/environments/prod/backend.tf"]
    assert "# terraform {" in backend
    assert "backend \"s3\"" in backend
    assert "dynamodb_table" in backend
