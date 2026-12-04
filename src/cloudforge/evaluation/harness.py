"""Gate C calibrated-simulation harness with explicit arm and metric semantics."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Literal

from cloudforge.autoscaler.admission import compute_concurrency_cap
from cloudforge.autoscaler.ewma import update_boot_latency_ewma, update_capacity_ewma
from cloudforge.autoscaler.holt import step_holt_controller
from cloudforge.config import load_defaults
from cloudforge.contracts.models import (
    AutoscalerConfig,
    BenchmarkRunResult,
    PodObservation,
    RuntimeAutoscalerState,
    TelemetryWindow,
)
from cloudforge.evaluation.arms import (
    ARM_A_RESOURCES,
    EXPERIMENT_CONFIGS,
    PILOT_APPS,
    PILOT_SCENARIOS,
    PILOT_SEEDS,
    ArmConfig,
    pilot_configs,
)
from cloudforge.evaluation.calibration import (
    artifact_sha256,
    load_calibrations,
)
from cloudforge.evaluation.scenarios import generate_scenario_windows

SLA_MS = load_defaults().evaluation.sla_ms
TAU_SECONDS = load_defaults().evaluation.tau_seconds
MAX_REPLICAS = load_defaults().evaluation.max_replicas
SERVICE_TIME_SECONDS = load_defaults().evaluation.service_time_seconds
CPU_SECONDS_PER_REQUEST = load_defaults().evaluation.cpu_seconds_per_request
S3_REGRESSION_TICK = load_defaults().evaluation.s3_regression_tick
_AUTOSCALING = load_defaults().autoscaling
_CALIBRATION = load_defaults().calibration


@dataclass(frozen=True)
class ResourceProfile:
    c_max_cpu_cores: float
    c_max_mem_bytes: int
    memory_request_bytes: int
    memory_limit_bytes: int
    m_idle_bytes: int
    delta_t_boot_seconds: float


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _resource_profile(cfg: ArmConfig, calibration) -> ResourceProfile:
    defaults = load_defaults().calibration
    if cfg.calibrated_resources:
        result = calibration.calibration
        m_idle = result.m_idle_bytes
        m_peak = result.m_peak_bytes
        return ResourceProfile(
            c_max_cpu_cores=result.c_max_cpu_cores,
            c_max_mem_bytes=result.c_max_mem_bytes,
            memory_request_bytes=math.ceil(
                m_idle + defaults.memory_request_headroom * (m_peak - m_idle)
            ),
            memory_limit_bytes=math.ceil(defaults.memory_limit_headroom * m_peak),
            m_idle_bytes=m_idle,
            delta_t_boot_seconds=result.delta_t_boot_seconds,
        )
    return ResourceProfile(
        c_max_cpu_cores=ARM_A_RESOURCES["limits_cpu_cores"],
        c_max_mem_bytes=ARM_A_RESOURCES["limits_memory_bytes"],
        memory_request_bytes=ARM_A_RESOURCES["requests_memory_bytes"],
        memory_limit_bytes=ARM_A_RESOURCES["limits_memory_bytes"],
        m_idle_bytes=35 * 1024 * 1024,
        delta_t_boot_seconds=15.0,
    )


def _weights(
    cfg: ArmConfig,
    calibration,
    *,
    route_ids: list[str],
) -> tuple[dict[str, float], dict[str, float]]:
    cpu = dict(calibration.calibration.w_cpu_cal)
    mem = dict(calibration.calibration.w_mem_cal)
    if cfg.uniform_weights and cpu and mem:
        uniform_cpu = mean(cpu.values())
        uniform_mem = mean(mem.values())
        cpu = {route_id: uniform_cpu for route_id in route_ids}
        mem = {route_id: uniform_mem for route_id in route_ids}
    return cpu, mem


def _weights_at(
    cfg: ArmConfig,
    calibration,
    s3_calibration,
    scenario: str,
    tick: int,
    *,
    route_ids: list[str],
) -> tuple[dict[str, float], dict[str, float], int | None]:
    cpu, mem = _weights(cfg, calibration, route_ids=route_ids)
    if scenario != "S3" or tick < 5 or s3_calibration is None:
        return cpu, mem, None
    s3 = s3_calibration.calibration
    changed = 0
    for route_id in route_ids:
        if route_id in s3.w_cpu_cal:
            if s3.w_cpu_cal[route_id] != cpu.get(route_id):
                changed += 1
            cpu[route_id] = s3.w_cpu_cal[route_id]
        if route_id in s3.w_mem_cal:
            mem[route_id] = s3.w_mem_cal[route_id]
    return cpu, mem, changed


def _latency_mean(overload: float) -> float:
    if overload <= 0.85:
        return 8.0 + 18.0 * overload
    return 20.0 + 90.0 * ((overload - 0.85) ** 1.4)


def _sample_latencies(
    rng: random.Random,
    *,
    count: int,
    overload: float,
) -> list[float]:
    mean_latency = _latency_mean(overload)
    sigma = 0.28
    mu = math.log(max(mean_latency, 0.5)) - 0.5 * sigma * sigma
    return [max(0.3, rng.lognormvariate(mu, sigma)) for _ in range(count)]


def simulate_single_run(
    cfg: ArmConfig,
    app_name: Literal["fastapi", "express"],
    scenario: Literal["S1", "S2", "S3", "S4"],
    seed: int,
    calibration,
    s3_calibration=None,
    *,
    calibration_sha256: str | None = None,
) -> BenchmarkRunResult:
    """Execute one calibrated-simulation run with measured calibration inputs."""
    route_ids = list(calibration.calibration.route_ids)
    resources = _resource_profile(cfg, calibration)
    rng = random.Random(seed)
    windows = generate_scenario_windows(app_name, scenario, seed, tau_seconds=TAU_SECONDS)
    auto_cfg = AutoscalerConfig(
        tau_seconds=TAU_SECONDS,
        n_min=cfg.min_replicas,
        n_max=MAX_REPLICAS,
        gamma_boot=_AUTOSCALING.gamma_boot,
        gamma_cap=_AUTOSCALING.gamma_cap,
    )
    state = RuntimeAutoscalerState(
        delta_t_boot_seconds=resources.delta_t_boot_seconds,
        c_max_cpu_cores=resources.c_max_cpu_cores,
        c_max_mem_bytes=resources.c_max_mem_bytes,
        current_replicas=cfg.min_replicas,
        last_scale_timestamp=0.0,
    )
    active_replicas = cfg.min_replicas
    pending_ready: list[tuple[float, int]] = []

    latency_samples: list[float] = []
    sla_count = 0
    total_requests = 0.0
    shed_requests = 0.0
    fivexx_requests = 0.0
    replica_seconds = 0.0
    actual_mem_bs = 0.0
    memory_peak = 0
    throttle_max = 0.0
    oom_kills = 0
    mape_errors: list[float] = []
    conv_errors: list[float] = []
    conv_cycle: int | None = None
    previous_forecast: float | None = None
    reprofiled_count: int | None = None

    for idx, window in enumerate(windows):
        now_ts = (idx + 1) * TAU_SECONDS
        boot_active = False
        still_booting: list[tuple[float, int]] = []
        for ready_at, target in pending_ready:
            if now_ts >= ready_at:
                if target > active_replicas:
                    active_replicas = target
                    if cfg.use_ewma:
                        state = update_boot_latency_ewma(
                            state,
                            resources.delta_t_boot_seconds,
                            gamma_boot=_AUTOSCALING.gamma_boot,
                        )
            else:
                still_booting.append((ready_at, target))
        pending_ready = still_booting
        boot_active = bool(pending_ready)

        cpu_weights, mem_weights, changed = _weights_at(
            cfg,
            calibration,
            s3_calibration,
            scenario,
            idx,
            route_ids=route_ids,
        )
        if changed is not None:
            reprofiled_count = changed

        demand_cpu = sum(
            cpu_weights.get(route_id, _CALIBRATION.w_cpu_uniform) * rps
            for route_id, rps in window.route_rates_rps.items()
        )
        demand_mem = sum(
            mem_weights.get(route_id, _CALIBRATION.w_mem_uniform) * rps
            for route_id, rps in window.route_rates_rps.items()
        )
        win_rps = sum(window.route_rates_rps.values())
        win_requests = win_rps * TAU_SECONDS
        total_requests += win_requests

        desired = active_replicas
        decision_forecast: float | None = None
        if cfg.kind == "hpa" or cfg.kind == "calibrated_hpa":
            utilization = demand_cpu / max(0.05, active_replicas * resources.c_max_cpu_cores)
            if utilization > cfg.hpa_threshold:
                desired = min(
                    MAX_REPLICAS,
                    max(
                        active_replicas + 1,
                        math.ceil(
                            active_replicas * utilization / cfg.hpa_threshold
                        ),
                    ),
                )
            elif (
                utilization < cfg.hpa_threshold * 0.6
                and active_replicas > cfg.min_replicas
            ):
                desired = max(cfg.min_replicas, active_replicas - 1)
        elif cfg.kind == "keda_rate":
            desired = min(MAX_REPLICAS, max(1, math.ceil(win_rps / 100.0)))
        else:
            state, decision = step_holt_controller(
                state,
                TelemetryWindow(
                    window_start_ts=window.window_start_ts,
                    tau_seconds=window.tau_seconds,
                    route_rates_rps=window.route_rates_rps,
                ),
                cpu_weights,
                mem_weights,
                auto_cfg,
                now_ts=now_ts,
            )
            desired = decision.desired_replicas
            decision_forecast = decision.l_hat_cpu
            if (
                previous_forecast is not None
                and idx >= 2
                and demand_cpu > 0.0
            ):
                mape_errors.append(
                    abs(previous_forecast - demand_cpu) / demand_cpu
                )
            previous_forecast = decision_forecast

        if desired > active_replicas and not any(
            target >= desired for _, target in pending_ready
        ):
            pending_ready.append(
                (now_ts + resources.delta_t_boot_seconds, desired)
            )
        elif desired < active_replicas:
            active_replicas = desired

        overload = demand_cpu / max(
            0.05, active_replicas * resources.c_max_cpu_cores
        )
        shed_fraction = 0.0
        if cfg.use_admission and boot_active and overload > 1.05:
            cap = compute_concurrency_cap(
                active_replicas,
                resources.c_max_cpu_cores,
                CPU_SECONDS_PER_REQUEST,
                SERVICE_TIME_SECONDS,
            )
            offered = win_rps * SERVICE_TIME_SECONDS
            shed_fraction = max(0.0, min(0.35, 1.0 - cap / max(1.0, offered)))
        shed_here = win_requests * shed_fraction
        shed_requests += shed_here
        admitted_here = win_requests - shed_here
        effective_overload = overload * (1.0 - shed_fraction)

        sample_count = min(500, max(50, int(admitted_here)))
        samples = _sample_latencies(
            rng, count=sample_count, overload=effective_overload
        )
        latency_samples.extend(samples)
        sla_count += sum(1 for sample in samples if sample > SLA_MS)
        if effective_overload > 1.35:
            fivexx_requests += admitted_here * min(
                0.15, (effective_overload - 1.35) * 0.2
            )

        pod_memory = resources.m_idle_bytes + demand_mem / max(1, active_replicas)
        memory_peak = max(memory_peak, int(pod_memory))
        if pod_memory > resources.memory_limit_bytes:
            oom_kills += 1
        capacity_cpu = active_replicas * resources.c_max_cpu_cores
        if demand_cpu > capacity_cpu:
            throttle_max = max(
                throttle_max, min(1.0, 1.0 - capacity_cpu / demand_cpu)
            )

        replica_seconds += active_replicas * TAU_SECONDS
        actual_mem_bs += (
            active_replicas * resources.m_idle_bytes + demand_mem
        ) * TAU_SECONDS

        if cfg.use_ewma:
            utilization = min(
                0.94, max(0.0, demand_cpu / max(0.05, capacity_cpu))
            )
            pod_obs = [
                PodObservation(
                    pod_name=f"pod-{index}",
                    cpu_usage_cores=demand_cpu / max(1, active_replicas),
                    cpu_utilization=utilization,
                    mem_working_set_bytes=int(pod_memory),
                    mem_utilization=min(
                        0.94,
                        max(
                            0.0,
                            pod_memory / max(1, resources.memory_limit_bytes),
                        ),
                    ),
                )
                for index in range(active_replicas)
            ]
            state = update_capacity_ewma(state, pod_obs, gamma_cap=_AUTOSCALING.gamma_cap)
            relative_error = abs(
                state.c_max_cpu_cores - resources.c_max_cpu_cores
            ) / resources.c_max_cpu_cores
            conv_errors.append(relative_error)
            if conv_cycle is None and relative_error <= 0.05:
                conv_cycle = idx + 1

    allocated_mem_bs = replica_seconds * resources.memory_request_bytes
    p95 = _percentile(latency_samples, 0.95)
    p99 = _percentile(latency_samples, 0.99)
    p50 = _percentile(latency_samples, 0.50)
    return BenchmarkRunResult(
        run_id=f"{cfg.config_label}:{app_name}:{scenario}:seed{seed}",
        execution_mode="calibrated_simulation",
        arm=cfg.arm,
        config_label=cfg.config_label,
        app_name=app_name,
        scenario=scenario,
        seed=seed,
        p50_latency_ms=round(p50, 4),
        p95_latency_ms=round(p95, 4),
        p99_latency_ms=round(p99, 4),
        latency_sample_count=len(latency_samples),
        request_count=int(total_requests),
        sla_violation_rate=round(sla_count / max(1, len(latency_samples)), 6),
        shed_429_rate=round(shed_requests / max(1.0, total_requests), 6),
        error_5xx_rate=round(fivexx_requests / max(1.0, total_requests), 6),
        oom_kills=oom_kills,
        memory_peak_bytes=memory_peak,
        cpu_throttle_ratio=round(throttle_max, 6),
        allocated_mem_byte_seconds=round(allocated_mem_bs, 1),
        actual_mem_byte_seconds=round(actual_mem_bs, 1),
        mem_utilization_efficiency=round(
            actual_mem_bs / allocated_mem_bs if allocated_mem_bs > 0 else 0.0, 6
        ),
        replica_seconds=round(replica_seconds, 2),
        mape=round(mean(mape_errors), 6) if mape_errors else 0.0,
        ewma_convergence_error=round(conv_errors[-1], 6) if conv_errors else 0.0,
        ewma_convergence_cycle=conv_cycle,
        reprofiled_routes_count=reprofiled_count,
        metric_source="simulated_samples",
        calibration_artifact_sha256=calibration_sha256,
        s3_regression_tick=S3_REGRESSION_TICK if scenario == "S3" else None,
    )


def run_campaign(
    calibration_dir: Path,
    configs: tuple[ArmConfig, ...],
    *,
    apps: tuple[str, ...] = ("fastapi", "express"),
    scenarios: tuple[str, ...] = ("S1", "S2", "S3", "S4"),
    seeds: tuple[int, ...] = (101, 202, 303, 404, 505),
) -> list[BenchmarkRunResult]:
    calibrations = load_calibrations(calibration_dir)
    hashes = {
        app: artifact_sha256(calibration_dir / f"{app}.json") for app in apps
    }
    results: list[BenchmarkRunResult] = []
    for cfg in configs:
        for app_name in apps:
            for scenario in scenarios:
                for seed in seeds:
                    results.append(
                        simulate_single_run(
                            cfg,
                            app_name,
                            scenario,
                            seed,
                            calibrations[app_name],
                            calibrations[f"{app_name}_s3"],
                            calibration_sha256=hashes[app_name],
                        )
                    )
    return results


def run_pilot_campaign(calibration_dir: Path) -> list[BenchmarkRunResult]:
    """Execute the approved 2 arms x 2 apps x 2 scenarios x 5 seeds = 40 runs."""
    results = run_campaign(
        calibration_dir,
        pilot_configs(),
        apps=PILOT_APPS,
        scenarios=PILOT_SCENARIOS,
        seeds=PILOT_SEEDS,
    )
    if len(results) != 40:
        raise AssertionError(f"pilot must contain 40 runs, got {len(results)}")
    return results


def run_480_campaign(
    benchmark_root: Path,
    calibration_dir: Path | None = None,
) -> list[BenchmarkRunResult]:
    """Enumerate the full 12 x 2 x 4 x 5 matrix; not run until pilot approval."""

    directory = calibration_dir or (benchmark_root.parent / "artifacts" / "gate_c" / "calibration")
    results = run_campaign(directory, EXPERIMENT_CONFIGS)
    if len(results) != 480:
        raise AssertionError(f"full matrix must contain 480 runs, got {len(results)}")
    return results
