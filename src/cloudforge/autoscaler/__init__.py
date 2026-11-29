"""Stage 4a/4b Proactive Autoscaling, Holt Controller & Online EWMA (autoscaling)."""

from cloudforge.autoscaler.admission import (
    ConcurrencyAdmissionController,
    compute_concurrency_cap,
)
from cloudforge.autoscaler.ewma import update_boot_latency_ewma, update_capacity_ewma
from cloudforge.autoscaler.holt import (
    compute_effective_demand,
    create_initial_state,
    step_holt_controller,
)
from cloudforge.autoscaler.k8s_scaler import KubernetesReplicaScaler, ReplicaScaler

__all__ = [
    "ConcurrencyAdmissionController",
    "KubernetesReplicaScaler",
    "ReplicaScaler",
    "compute_concurrency_cap",
    "compute_effective_demand",
    "create_initial_state",
    "step_holt_controller",
    "update_boot_latency_ewma",
    "update_capacity_ewma",
]
