"""Helm chart rendering and honest calibration/provenance values."""

from __future__ import annotations

import yaml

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


def _config(*, relaxed: bool = False, n_max: int = 20) -> CompilerConfig:
    return CompilerConfig(
        app_name="helm-test",
        framework="fastapi",
        support_tier="tier1_native",
        port=8000,
        health_path="/health",
        hostname="helm.example.com",
        n_max=n_max,
        stateless_confirmed=True,
        relaxed_security_context=relaxed,
        writable_paths=["/tmp", "/var/cache/app"],
        backing_services=[
            BackingServiceInput(name="redis", engine="valkey"),
            BackingServiceInput(name="postgres"),
            BackingServiceInput(name="mongodb"),
        ],
    )


def test_chart_files_and_values_parse() -> None:
    bundle = render_bundle(_config(), _bounds())
    chart = "deploy/helm/helm-test"
    assert f"{chart}/Chart.yaml" in bundle.helm_files
    assert f"{chart}/values.yaml" in bundle.helm_files
    values = yaml.safe_load(bundle.helm_files[f"{chart}/values.yaml"])
    assert values["app"]["name"] == "helm-test"
    assert values["calibration"]["available"] is True
    assert values["calibration"]["cMaxCpuCores"] == 1.0
    assert values["securityContext"]["runAsNonRoot"] is True
    assert values["backingServices"] == [
        {"name": "valkey", "port": 6380},
        {"name": "postgres", "port": 5432},
        {"name": "mongodb", "port": 27017},
    ]


def test_fallback_chart_has_no_fake_calibrated_values() -> None:
    bundle = render_bundle(_config(), None)
    chart = "deploy/helm/helm-test"
    values = yaml.safe_load(bundle.helm_files[f"{chart}/values.yaml"])
    assert values["calibration"]["available"] is False
    assert values["calibration"]["cMaxCpuCores"] is None
    assert values["calibration"]["source"] == "not_measured"


def test_relaxed_context_is_explicit_and_never_uses_run_as_user_zero() -> None:
    bundle = render_bundle(_config(relaxed=True), _bounds())
    chart = "deploy/helm/helm-test"
    values = yaml.safe_load(bundle.helm_files[f"{chart}/values.yaml"])
    assert values["securityContext"]["runAsNonRoot"] is False
    assert values["securityContext"]["readOnlyRootFilesystem"] is False
    deployment = bundle.helm_files[f"{chart}/templates/deployment.yaml"]
    assert "runAsUser: 0" not in deployment
    assert "emptyDir: {}" in deployment
    assert 'mountPath: "/var/cache/app"' in deployment


def test_network_policy_contains_detected_data_ports() -> None:
    bundle = render_bundle(_config(), _bounds())
    policy = bundle.helm_files[
        "deploy/helm/helm-test/templates/networkpolicy.yaml"
    ]
    assert "port: 6380" in policy
    assert "port: 5432" in policy
    assert "port: 27017" in policy


def test_external_secret_and_autoscaler_provenance() -> None:
    bundle = render_bundle(_config(), _bounds())
    helm = bundle.helm_files
    external = helm["deploy/helm/helm-test/templates/external-secret.yaml"]
    assert "kind: ExternalSecret" in external
    assert "ClusterSecretStore" in external
    autoscaler = helm["deploy/helm/helm-test/templates/autoscaler.yaml"]
    assert "CF_N_MAX" in autoscaler
    assert "CF_C_MAX_CPU" in autoscaler
    assert "CF_PRIOR_KIND" in autoscaler


def test_hpa_and_pdb_only_when_n_max_is_greater_than_one() -> None:
    multi = render_bundle(_config(n_max=5), _bounds())
    assert "deploy/helm/helm-test/templates/pdb.yaml" in multi.helm_files
    assert "deploy/helm/helm-test/templates/hpa.yaml" in multi.helm_files

    single = render_bundle(
        CompilerConfig(
            app_name="helm-test",
            framework="fastapi",
            support_tier="tier2_universal",
            stateless_confirmed=False,
            n_max=5,
        ),
        _bounds(),
    )
    assert "deploy/helm/helm-test/templates/pdb.yaml" not in single.helm_files
    assert "deploy/helm/helm-test/templates/hpa.yaml" not in single.helm_files
