"""Authenticated Holt/EWMA simulation series for the Sprint 10 chart drawer."""

from __future__ import annotations

from pathlib import Path

from cloudforge.autoscaler.ewma import update_capacity_ewma
from cloudforge.autoscaler.holt import step_holt_controller
from cloudforge.contracts.models import (
    AutoscalerConfig,
    PodObservation,
    RuntimeAutoscalerState,
)
from cloudforge.control_plane.models import SimulationOut, SimulationPoint, SimulationRequest
from cloudforge.control_plane.settings import Settings
from cloudforge.evaluation.arms import get_config
from cloudforge.evaluation.calibration import load_calibrations
from cloudforge.evaluation.scenarios import generate_scenario_windows


def _calibration_dir(settings: Settings) -> Path:
    return Path(settings.evidence_root) / "gate_c" / "calibration"


def simulate_holt_series(settings: Settings, request: SimulationRequest) -> SimulationOut:
    calibration_dir = _calibration_dir(settings)
    calibrations = load_calibrations(calibration_dir)
    calibration = calibrations[request.app]
    s3_calibration = calibrations.get(f"{request.app}_s3")
    config = get_config(request.arm)
    result = calibration.calibration
    route_ids = list(result.route_ids)
    cpu_weights = dict(result.w_cpu_cal)
    mem_weights = dict(result.w_mem_cal)
    state = RuntimeAutoscalerState(
        delta_t_boot_seconds=result.delta_t_boot_seconds,
        c_max_cpu_cores=result.c_max_cpu_cores,
        c_max_mem_bytes=result.c_max_mem_bytes,
        current_replicas=config.min_replicas,
        last_scale_timestamp=0.0,
    )
    auto_config = AutoscalerConfig(
        tau_seconds=5.0,
        n_min=config.min_replicas,
        n_max=20,
        gamma_boot=0.2,
        gamma_cap=0.1,
    )
    windows = generate_scenario_windows(
        request.app, request.scenario, request.seed, tau_seconds=5.0
    )[: request.ticks]
    active_replicas = config.min_replicas
    series: list[SimulationPoint] = []
    for index, window in enumerate(windows):
        if request.scenario == "S3" and index >= 5 and s3_calibration is not None:
            for route_id in route_ids:
                cpu_weights[route_id] = s3_calibration.calibration.w_cpu_cal.get(
                    route_id, cpu_weights.get(route_id, 0.001)
                )
                mem_weights[route_id] = s3_calibration.calibration.w_mem_cal.get(
                    route_id, mem_weights.get(route_id, 1024.0)
                )
        state, decision = step_holt_controller(
            state,
            window,
            cpu_weights,
            mem_weights,
            auto_config,
            now_ts=(index + 1) * 5.0,
        )
        desired = decision.desired_replicas
        boot_window_active = desired > active_replicas
        active_replicas = desired
        rps = sum(window.route_rates_rps.values())
        demand_cpu = sum(
            cpu_weights.get(route_id, 0.001) * rate
            for route_id, rate in window.route_rates_rps.items()
        )
        capacity_cpu = max(0.05, active_replicas * state.c_max_cpu_cores)
        overload = demand_cpu / capacity_cpu
        shed_429 = (
            max(0.0, min(1.0, 1.0 - capacity_cpu / demand_cpu))
            if boot_window_active and demand_cpu > 0.0
            else 0.0
        )
        throttle_ratio = max(0.0, min(1.0, 1.0 - capacity_cpu / demand_cpu)) if demand_cpu else 0.0
        utilization = min(0.94, max(0.0, overload))
        if 0.15 <= utilization <= 0.95 and active_replicas > 0:
            state = update_capacity_ewma(
                state,
                [
                    PodObservation(
                        pod_name=f"sim-pod-{index}",
                        cpu_usage_cores=demand_cpu / active_replicas,
                        cpu_utilization=utilization,
                        mem_working_set_bytes=result.m_idle_bytes,
                        mem_utilization=0.5,
                    )
                ],
                gamma_cap=0.1,
            )
        series.append(
            SimulationPoint(
                tick=index + 1,
                rps=round(rps, 4),
                l_cpu=round(state.l_cpu, 6),
                l_hat_cpu=round(decision.l_hat_cpu, 6),
                desired_replicas=desired,
                active_replicas=active_replicas,
                boot_window_active=boot_window_active,
                shed_429=round(shed_429, 6),
                ewma_cpu=round(state.c_max_cpu_cores, 6),
                throttle_ratio=round(throttle_ratio, 6),
            )
        )
    return SimulationOut(
        app=request.app,
        scenario=request.scenario,
        arm=request.arm,
        seed=request.seed,
        series=series,
    )
