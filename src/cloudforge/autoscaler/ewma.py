"""Online EWMA node-portability adaptation (Q-28 Option 1, Q-36 Option 1)."""

from __future__ import annotations

from cloudforge.contracts.models import PodObservation, RuntimeAutoscalerState


def update_boot_latency_ewma(
    state: RuntimeAutoscalerState,
    observed_boot_seconds: float,
    gamma_boot: float = 0.2,
) -> RuntimeAutoscalerState:
    """Update Delta t_boot via EWMA when a new pod becomes Ready."""
    if observed_boot_seconds < 0.0:
        raise ValueError(f"observed_boot_seconds must be non-negative, got {observed_boot_seconds}")
    updated_boot = (1.0 - gamma_boot) * state.delta_t_boot_seconds + (
        gamma_boot * observed_boot_seconds
    )
    return state.model_copy(update={"delta_t_boot_seconds": updated_boot})


def update_capacity_ewma(
    state: RuntimeAutoscalerState,
    pod_observations: list[PodObservation],
    gamma_cap: float = 0.1,
    min_utilization: float = 0.15,
    max_utilization: float = 0.95,
) -> RuntimeAutoscalerState:
    """Update C_max,cpu and C_max,mem via additive EWMA across active pods (Q-36 Option 1).

    Filters out noisy near-idle windows (utilization < min_utilization) and saturated
    windows (> max_utilization), and rejects non-positive C_obs.
    """
    if not pod_observations:
        return state

    cpu_obs_list: list[float] = []
    mem_obs_list: list[float] = []

    for pod in pod_observations:
        if min_utilization <= pod.cpu_utilization <= max_utilization:
            c_obs_cpu = pod.cpu_usage_cores / pod.cpu_utilization
            if c_obs_cpu <= 0.0:
                raise ValueError(f"Non-positive C_obs,cpu={c_obs_cpu} for pod {pod.pod_name}")
            cpu_obs_list.append(c_obs_cpu)

        if min_utilization <= pod.mem_utilization <= max_utilization:
            c_obs_mem = pod.mem_working_set_bytes / pod.mem_utilization
            if c_obs_mem <= 0.0:
                raise ValueError(f"Non-positive C_obs,mem={c_obs_mem} for pod {pod.pod_name}")
            mem_obs_list.append(c_obs_mem)

    new_cpu = state.c_max_cpu_cores
    if cpu_obs_list:
        mean_cpu_obs = sum(cpu_obs_list) / len(cpu_obs_list)
        new_cpu = (1.0 - gamma_cap) * state.c_max_cpu_cores + gamma_cap * mean_cpu_obs

    new_mem = state.c_max_mem_bytes
    if mem_obs_list:
        mean_mem_obs = sum(mem_obs_list) / len(mem_obs_list)
        new_mem = max(
            1,
            round((1.0 - gamma_cap) * state.c_max_mem_bytes + gamma_cap * mean_mem_obs),
        )

    return state.model_copy(
        update={
            "c_max_cpu_cores": new_cpu,
            "c_max_mem_bytes": new_mem,
        }
    )
