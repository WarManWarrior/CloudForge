"""Structural validation of the Gate B live manifests (no cluster)."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE_B = REPO_ROOT / "config" / "gate_b"


def _documents() -> list[dict]:
    docs: list[dict] = []
    for path in sorted(GATE_B.glob("*.yaml")):
        for document in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if isinstance(document, dict):
                docs.append(document)
    return docs


def test_expected_gate_b_objects_exist() -> None:
    docs = _documents()
    kinds = {doc.get("kind") for doc in docs}
    assert {
        "Namespace",
        "ServiceAccount",
        "Role",
        "RoleBinding",
        "ConfigMap",
        "Deployment",
        "Service",
        "NetworkPolicy",
        "Pod",
        "Job",
    } <= kinds
    deployments = [doc for doc in docs if doc.get("kind") == "Deployment"]
    assert {doc["metadata"]["name"] for doc in deployments} == {
        "gateb-fastapi",
        "gateb-controller",
    }


def test_app_and_probe_disable_service_account_tokens() -> None:
    docs = _documents()
    deployments = {doc["metadata"]["name"]: doc for doc in docs if doc.get("kind") == "Deployment"}
    app_spec = deployments["gateb-fastapi"]["spec"]["template"]["spec"]
    assert app_spec["automountServiceAccountToken"] is False
    probe = next(doc for doc in docs if doc.get("kind") == "Pod")
    assert probe["spec"]["automountServiceAccountToken"] is False
    controller = deployments["gateb-controller"]["spec"]["template"]["spec"]
    assert controller["serviceAccountName"] == "gateb-controller"


def test_networkpolicy_denies_external_egress_for_probe() -> None:
    docs = _documents()
    policies = [doc for doc in docs if doc.get("kind") == "NetworkPolicy"]
    probe = next(doc for doc in policies if doc["metadata"]["name"] == "gateb-probe")
    assert probe["spec"]["policyTypes"] == ["Egress"]
    egress = probe["spec"]["egress"]
    peers = [peer for rule in egress for peer in rule.get("to", [])]
    assert any(
        peer.get("podSelector", {}).get("matchLabels", {}).get("app")
        == "gateb-fastapi"
        for peer in peers
    )
    assert any(
        peer.get("podSelector", {}).get("matchLabels", {}).get("k8s-app") == "kube-dns"
        for peer in peers
    )

    app_policy = next(doc for doc in policies if doc["metadata"]["name"] == "gateb-app")
    assert app_policy["spec"]["egress"] == []
