"""Workload NetworkPolicy generation is separate from the Q-12 sandbox policy."""

from __future__ import annotations

import pytest
import yaml

from cloudforge.compiler.network_policy import (
    generate_workload_network_policy,
    workload_network_policy_warning,
)
from cloudforge.contracts.models import CompilerConfig


def test_workload_policy_has_default_deny_and_declared_namespace_dns_rules() -> None:
    policy = yaml.safe_load(
        generate_workload_network_policy(
            app_name="payments-api",
            namespace="payments",
            port=8000,
        )
    )
    assert policy["kind"] == "NetworkPolicy"
    assert policy["metadata"]["name"] == "payments-api-workload"
    spec = policy["spec"]
    assert spec["podSelector"]["matchLabels"]["app"] == "payments-api"
    assert spec["policyTypes"] == ["Ingress", "Egress"]
    assert spec["ingress"][0]["from"][0]["namespaceSelector"]["matchLabels"][
        "kubernetes.io/metadata.name"
    ] == "payments"
    assert spec["ingress"][0]["ports"] == [{"protocol": "TCP", "port": 8000}]
    assert spec["egress"][0]["to"][0]["namespaceSelector"]["matchLabels"][
        "kubernetes.io/metadata.name"
    ] == "payments"
    dns = spec["egress"][1]
    assert dns["ports"] == [
        {"protocol": "UDP", "port": 53},
        {"protocol": "TCP", "port": 53},
    ]
    assert "External dependencies will be blocked" in workload_network_policy_warning()


def test_workload_policy_only_allows_explicit_external_cidr_and_ports() -> None:
    rules = [
        CompilerConfig(
            app_name="payments-api",
            framework="fastapi",
            network_policy_egress_allowlist=[
                {"cidr": "203.0.113.0/24", "ports": [443], "protocol": "TCP"}
            ],
        ).network_policy_egress_allowlist[0]
    ]
    policy = yaml.safe_load(
        generate_workload_network_policy(
            app_name="payments-api",
            namespace="payments",
            port=8000,
            egress_allowlist=rules,
        )
    )
    external = policy["spec"]["egress"][-1]
    assert external == {
        "to": [{"ipBlock": {"cidr": "203.0.113.0/24"}}],
        "ports": [{"protocol": "TCP", "port": 443}],
    }
    assert "explicitly reviewed CIDR/port rules" in workload_network_policy_warning(rules)


def test_invalid_egress_networks_fail_validation() -> None:
    with pytest.raises(ValueError, match="network policy CIDR"):
        CompilerConfig(
            app_name="payments-api",
            framework="fastapi",
            network_policy_egress_allowlist=[
                {"cidr": "not-an-address", "ports": [443]}
            ],
        )
    with pytest.raises(ValueError, match="between 1 and 65535"):
        CompilerConfig(
            app_name="payments-api",
            framework="fastapi",
            network_policy_egress_allowlist=[
                {"cidr": "203.0.113.0/24", "ports": [70000]}
            ],
        )
