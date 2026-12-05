"""Generate a workload NetworkPolicy, distinct from the sandbox Q-12 policy."""

from __future__ import annotations

import yaml

from cloudforge.contracts.models import NetworkEgressRule
from cloudforge.sanitize import validate_dns_label


def generate_workload_network_policy(
    *,
    app_name: str,
    namespace: str,
    port: int,
    egress_allowlist: list[NetworkEgressRule] | None = None,
) -> str:
    """Create default-deny workload policy with explicit namespace/DNS/CIDR allows.

    Standard Kubernetes NetworkPolicy cannot express FQDN allowlists. External
    integrations therefore require the operator to provide reviewed CIDRs (or
    a platform-specific policy mechanism) before applying the artifact.
    """
    validate_dns_label(app_name, "app_name")
    validate_dns_label(namespace, "namespace")
    if not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")

    egress = [
        {
            "to": [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": namespace}
                    }
                }
            ]
        },
        {
            "to": [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": "kube-system"}
                    },
                    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
                }
            ],
            "ports": [
                {"protocol": "UDP", "port": 53},
                {"protocol": "TCP", "port": 53},
            ],
        },
    ]
    for rule in egress_allowlist or []:
        egress.append(
            {
                "to": [{"ipBlock": {"cidr": rule.cidr}}],
                "ports": [
                    {"protocol": rule.protocol, "port": allowed_port}
                    for allowed_port in rule.ports
                ],
            }
        )

    manifest = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {
            "name": f"{app_name[:48].rstrip('-')}-workload",
            "namespace": namespace,
            "labels": {"app": app_name, "managed-by": "cloudforge"},
        },
        "spec": {
            "podSelector": {"matchLabels": {"app": app_name}},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [
                {
                    "from": [
                        {
                            "namespaceSelector": {
                                "matchLabels": {"kubernetes.io/metadata.name": namespace}
                            }
                        }
                    ],
                    "ports": [{"protocol": "TCP", "port": port}],
                }
            ],
            "egress": egress,
        },
    }
    return yaml.safe_dump(manifest, sort_keys=False)


def workload_network_policy_warning(
    egress_allowlist: list[NetworkEgressRule] | None = None,
) -> str:
    if egress_allowlist:
        return (
            "Workload NetworkPolicy defaults to deny ingress/egress, with same-namespace, "
            "DNS, and the explicitly reviewed CIDR/port rules allowed. Verify external "
            "dependencies and policy behavior in the target cluster before applying."
        )
    return (
        "Workload NetworkPolicy defaults to deny ingress/egress except same-namespace "
        "traffic and cluster DNS. External dependencies will be blocked until reviewed "
        "egress CIDRs are explicitly configured. This is separate from the Q-12 sandbox policy."
    )
