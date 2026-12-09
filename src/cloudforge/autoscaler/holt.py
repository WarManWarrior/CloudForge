"""2-tick warmup Holt's Linear Method forecaster & first-binding controller (autoscaling)."""

from __future__ import annotations

import math

from cloudforge.contracts.models import (
    AutoscalerConfig,
    CalibrationResult,
    RuntimeAutoscalerState,
    ScalingDecision,
    TelemetryWindow,
)


def create_initial_state(
    calibration: CalibrationResult,
    current_replicas: int = 1,
    now_ts: float = 0.0,
) -> RuntimeAutoscalerState:
    """Create initial RuntimeAutoscalerState seeded from Stage 3b CalibrationResult."""
    return RuntimeAutoscalerState(
        tick=0,
        l_cpu=0.0,
        b_cpu=0.0,
        l_mem=0.0,
        b_mem=0.0,
        delta_t_boot_seconds=calibration.delta_t_boot_seconds,
        c_max_cpu_cores=calibration.c_max_cpu_cores,
        c_max_mem_bytes=calibration.c_max_mem_bytes,
        current_replicas=current_replicas,
        last_scale_timestamp=now_ts,
    )


def compute_effective_demand(
    window: TelemetryWindow,
    w_cpu_cal: dict[str, float],
    w_mem_cal: dict[str, float],
    config: AutoscalerConfig,
) -> tuple[float, float]:
    """Compute L_d(t) = sum(w_i,d^cal * lambda_i(t)) with Q-17 fallback priors."""
    l_cpu = 0.0
    l_mem = 0.0
    for rid, rps in window.route_rates_rps.items():
        if rps <= 0.0:
            continue
        l_cpu += w_cpu_cal.get(rid, config.w_cpu_uniform) * rps
        l_mem += w_mem_cal.get(rid, config.w_mem_uniform) * rps

    if window.unknown_route_rps > 0.0:
        l_cpu += config.w_cpu_uniform * window.unknown_route_rps
        l_mem += config.w_mem_uniform * window.unknown_route_rps

    return l_cpu, l_mem


def step_holt_controller(
    state: RuntimeAutoscalerState,
    window: TelemetryWindow,
    w_cpu_cal: dict[str, float],
    w_mem_cal: dict[str, float],
    config: AutoscalerConfig | None = None,
    now_ts: float = 0.0,
) -> tuple[RuntimeAutoscalerState, ScalingDecision]:
    """Execute one tau-tick of the 2-tick warmup Holt + first-binding controller."""
    cfg = config or AutoscalerConfig()
    l_cpu_obs, l_mem_obs = compute_effective_demand(window, w_cpu_cal, w_mem_cal, cfg)
    return step_holt_from_demand(state, l_cpu_obs, l_mem_obs, cfg, now_ts)


def step_holt_from_demand(
    state: RuntimeAutoscalerState,
    l_cpu_obs: float,
    l_mem_obs: float,
    config: AutoscalerConfig | None = None,
    now_ts: float = 0.0,
) -> tuple[RuntimeAutoscalerState, ScalingDecision]:
    """Advance Holt with directly observed demand.

    Kubernetes derives ``l_*_obs`` from per-route rates; AWS ECS derives it from
    CloudWatch utilisation. Both then share the identical warmup, trend, forecast,
    first-binding and cooldown logic below.
    """
    cfg = config or AutoscalerConfig()
    if state.c_max_cpu_cores <= 0.0 or state.c_max_mem_bytes <= 0:
        raise ValueError("Capacities C_max,cpu and C_max,mem must be strictly positive")

    tick = state.tick + 1

    # Q-03: 2-tick explicit warmup (t=1 level init, t=2 explicit trend init).
    if tick == 1:
        next_state = state.model_copy(
            update={
                "tick": tick,
                "l_cpu": l_cpu_obs,
                "b_cpu": 0.0,
                "l_mem": l_mem_obs,
                "b_mem": 0.0,
            }
        )
        decision = ScalingDecision(
            tick=tick,
            l_cpu=l_cpu_obs,
            l_mem=l_mem_obs,
            l_hat_cpu=l_cpu_obs,
            l_hat_mem=l_mem_obs,
            binding_resource="cpu",
            raw_desired_replicas=state.current_replicas,
            desired_replicas=state.current_replicas,
            cooldown_active=False,
            action="warmup",
        )
        return next_state, decision

    if tick == 2:
        b_cpu_2 = l_cpu_obs - state.l_cpu
        b_mem_2 = l_mem_obs - state.l_mem
        next_state = state.model_copy(
            update={
                "tick": tick,
                "l_cpu": l_cpu_obs,
                "b_cpu": b_cpu_2,
                "l_mem": l_mem_obs,
                "b_mem": b_mem_2,
            }
        )
        decision = ScalingDecision(
            tick=tick,
            l_cpu=l_cpu_obs,
            l_mem=l_mem_obs,
            l_hat_cpu=l_cpu_obs,
            l_hat_mem=l_mem_obs,
            binding_resource="cpu",
            raw_desired_replicas=state.current_replicas,
            desired_replicas=state.current_replicas,
            cooldown_active=False,
            action="warmup",
        )
        return next_state, decision

    # t >= 3: Holt level & trend updates + Delta t_boot horizon forecast.
    l_cpu_new = cfg.alpha * l_cpu_obs + (1.0 - cfg.alpha) * (state.l_cpu + state.b_cpu)
    b_cpu_new = cfg.beta * (l_cpu_new - state.l_cpu) + (1.0 - cfg.beta) * state.b_cpu

    l_mem_new = cfg.alpha * l_mem_obs + (1.0 - cfg.alpha) * (state.l_mem + state.b_mem)
    b_mem_new = cfg.beta * (l_mem_new - state.l_mem) + (1.0 - cfg.beta) * state.b_mem

    horizon = state.delta_t_boot_seconds / cfg.tau_seconds
    l_hat_cpu = max(0.0, l_cpu_new + horizon * b_cpu_new)
    l_hat_mem = max(0.0, l_mem_new + horizon * b_mem_new)

    n_cpu = math.ceil(l_hat_cpu / (state.c_max_cpu_cores * cfg.theta_safety))
    n_mem = math.ceil(l_hat_mem / (state.c_max_mem_bytes * cfg.theta_safety))
    binding: str = "cpu" if n_cpu >= n_mem else "mem"

    raw_desired = min(cfg.n_max, max(cfg.n_min, max(n_cpu, n_mem)))

    cooldown_active = False
    desired = raw_desired
    last_scale_ts = state.last_scale_timestamp

    if raw_desired > state.current_replicas:
        action = "scale_up"
        last_scale_ts = now_ts
    elif raw_desired < state.current_replicas:
        if (now_ts - state.last_scale_timestamp) < cfg.scale_down_cooldown_seconds:
            desired = state.current_replicas
            cooldown_active = True
            action = "hold"
        else:
            action = "scale_down"
            last_scale_ts = now_ts
    else:
        action = "hold"

    next_state = state.model_copy(
        update={
            "tick": tick,
            "l_cpu": l_cpu_new,
            "b_cpu": b_cpu_new,
            "l_mem": l_mem_new,
            "b_mem": b_mem_new,
            "current_replicas": desired,
            "last_scale_timestamp": last_scale_ts,
        }
    )
    decision = ScalingDecision(
        tick=tick,
        l_cpu=l_cpu_obs,
        l_mem=l_mem_obs,
        l_hat_cpu=l_hat_cpu,
        l_hat_mem=l_hat_mem,
        binding_resource=binding,  # type: ignore[arg-type]
        raw_desired_replicas=raw_desired,
        desired_replicas=desired,
        cooldown_active=cooldown_active,
        action=action,  # type: ignore[arg-type]
    )
    return next_state, decision
