"""Pluggable replica-scaler contract shared by Kubernetes and AWS ECS.

The Holt + EWMA decision logic is deliberately independent of the actuator:
it produces a desired replica count, and any bound scaler applies it. The
Kubernetes controller keeps using :class:`KubernetesReplicaScaler` through
:class:`KubernetesBoundScaler`, while the ECS autoscaler implements the same
contract with :class:`cloudforge.deploy.ecs_scaler.EcsReplicaScaler`.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class ScalingError(RuntimeError):
    """Actuator failure with a message safe to show to the deployment owner."""


@runtime_checkable
class ReplicaScaler(Protocol):
    """A target-bound actuator that can apply a desired replica count."""

    def scale(self, replicas: int) -> None:
        """Apply ``replicas`` to the bound workload."""
        ...


class KubernetesBoundScaler:
    """Adapt the namespace-bound Kubernetes scaler to the generic contract."""

    def __init__(
        self,
        scaler: object,
        namespace: str,
        deployment_name: str,
    ) -> None:
        self._scaler = scaler
        self._namespace = namespace
        self._deployment_name = deployment_name

    def scale(self, replicas: int) -> None:
        self._scaler.scale(  # type: ignore[attr-defined]
            self._namespace, self._deployment_name, replicas
        )


__all__ = ["KubernetesBoundScaler", "ReplicaScaler", "ScalingError"]
