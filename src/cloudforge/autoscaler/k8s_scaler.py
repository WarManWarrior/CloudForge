"""Injectable Kubernetes Deployment replica scaling adapter."""

from __future__ import annotations

from typing import Protocol


class ReplicaScaler(Protocol):
    """Protocol for applying desired replica counts to a workload Deployment."""

    def scale(self, namespace: str, deployment_name: str, replicas: int) -> None:
        """Set Deployment replica count."""
        ...


class KubernetesReplicaScaler:
    """ReplicaScaler backed by the official Kubernetes Python client."""

    def __init__(self, apps_v1_api: object | None = None) -> None:
        if apps_v1_api is None:
            from kubernetes import client, config

            try:
                config.load_incluster_config()
            except Exception:
                config.load_kube_config()
            apps_v1_api = client.AppsV1Api()
        self._api = apps_v1_api

    def scale(self, namespace: str, deployment_name: str, replicas: int) -> None:
        """Patch the Kubernetes Deployment scale subresource."""
        body = {"spec": {"replicas": replicas}}
        self._api.patch_namespaced_deployment_scale(  # type: ignore[attr-defined]
            name=deployment_name,
            namespace=namespace,
            body=body,
        )
