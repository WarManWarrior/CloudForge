"""480-run 7-arm experimental harness grounded in Stage 1/3/4 (research-validation)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.autoscaler.admission import ConcurrencyAdmissionController
from cloudforge.autoscaler.ewma import update_boot_latency_ewma, update_capacity_ewma
from cloudforge.autoscaler.holt import step_holt_controller
from cloudforge.contracts.models import (
    AutoscalerConfig,
    BenchmarkRunResult,
    PodObservation,
    RuntimeAutoscalerState,
)
from cloudforge.evaluation.scenarios import (
    generate_scenario_windows,
    verify_s3_selective_reprofiling,
)


@dataclass(frozen=True)
class ArmConfig:
    arm: str
    config_label: str
    hpa_threshold: float = 0.70
    min_replicas: int = 1


# 12 configurations (7 arms, with Arm B's 6 sweep points per Q-14 Revision 2)
EXPERIMENT_CONFIGS: tuple[ArmConfig, ...] = (
    ArmConfig("Arm-A", "Arm-A-static-1", min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu50-min1", hpa_threshold=0.50, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu50-min2", hpa_threshold=0.50, min_replicas=2),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu70-min1", hpa_threshold=0.70, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu70-min2", hpa_threshold=0.70, min_replicas=2),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu85-min1", hpa_threshold=0.85, min_replicas=1),
    ArmConfig("Arm-B", "Arm-B-hpa-cpu85-min2", hpa_threshold=0.85, min_replicas=2),
    ArmConfig("Arm-C", "Arm-C-keda-rate"),
    ArmConfig("Arm-D", "Arm-D-cloudforge-uncalibrated"),
    ArmConfig("Arm-E", "Arm-E-calibrated-hpa", hpa_threshold=0.70, min_replicas=1),
    ArmConfig("Arm-F", "Arm-F-cloudforge-no-ewma"),
    ArmConfig("Arm-G", "Arm-G-cloudforge-full"),
)

_PAIRED_SEEDS = (101, 202, 303, 404, 505)


def _true_route_weights(
    app_name: Literal["fastapi", "express"],
    scenario: Literal["S1", "S2", "S3", "S4"],
) -> tuple[dict[str, float], dict[str, float]]:
    if app_name == "fastapi":
        w_cpu = {
            "fastapi:GET:/health": 0.0007,
            "fastapi:GET:/pbkdf2": 0.0110,
            "fastapi:GET:/matrix": 0.0120 if scenario == "S3" else 0.0025,
            "fastapi:GET:/buffer": 0.0030,
        }
        w_mem = {
            "fastapi:GET:/health": 400.0,
            "fastapi:GET:/pbkdf2": 1800.0,
            "fastapi:GET:/matrix": 1200.0,
            "fastapi:GET:/buffer": 45000.0,
        }
    else:
        w_cpu = {
            "express:GET:/health": 0.0004,
            "express:GET:/pbkdf2": 0.0095,
            "express:GET:/matrix": 0.0105 if scenario == "S3" else 0.0018,
            "express:GET:/buffer": 0.0038,
        }
        w_mem = {
            "express:GET:/health": 2000.0,
            "express:GET:/pbkdf2": 18000.0,
            "express:GET:/matrix": 5000.0,
            "express:GET:/buffer": 70000.0,
        }
    return w_cpu, w_mem


def simulate_single_run(
    cfg: ArmConfig,
    app_name: Literal["fastapi", "express"],
    scenario: Literal["S1", "S2", "S3", "S4"],
    seed: int,
    static_w_cpu: dict[str, float],
    static_w_mem: dict[str, float],
    s3_reprofile_count: int | None = None,
) -> BenchmarkRunResult:
    """Execute one deterministic calibrated-simulation run for (cfg, app, scenario, seed)."""
    tau = 5.0
    sla_ms = 50.0
    true_w_cpu, true_w_mem = _true_route_weights(app_name, scenario)

    # Node B -> Node A transfer in S4 (Q-35 Option 1)
    init_boot = 25.0 if scenario == "S4" else 15.0
    target_boot = 12.0 if scenario == "S4" else 15.0
    init_c_cpu = 0.65 if scenario == "S4" else 1.20
    target_c_cpu = 1.35 if scenario == "S4" else 1.20
    init_c_mem = 90_000_000 if scenario == "S4" else 140_000_000
    target_c_mem = 150_000_000 if scenario == "S4" else 140_000_000

    mem_request_bytes = 180 * 1024 * 1024
    m_idle_bytes = 35 * 1024 * 1024

    use_cloudforge = cfg.arm in {"Arm-D", "Arm-F", "Arm-G"}
    use_ewma = cfg.arm == "Arm-G"
    use_admission = cfg.arm == "Arm-G"
    use_static_only = cfg.arm == "Arm-D"

    model_w_cpu = static_w_cpu if use_static_only else true_w_cpu
    model_w_mem = static_w_mem if use_static_only else true_w_mem
    if scenario == "S3" and cfg.arm == "Arm-D":
        # Uncalibrated arm lacks post-commit S3 calibration
        model_w_cpu = static_w_cpu

    auto_cfg = AutoscalerConfig(
        tau_seconds=tau,
        n_min=cfg.min_replicas,
        n_max=20,
        gamma_boot=0.2,
        gamma_cap=0.1,
    )
    state = RuntimeAutoscalerState(
        delta_t_boot_seconds=init_boot,
        c_max_cpu_cores=init_c_cpu,
        c_max_mem_bytes=init_c_mem,
        current_replicas=cfg.min_replicas,
        last_scale_timestamp=0.0,
    )
    admission = ConcurrencyAdmissionController(
        active_replicas=cfg.min_replicas,
        c_max_cpu_cores=init_c_cpu,
        cpu_seconds_per_request=0.004,
        service_time_seconds=0.04,
    )

    windows = generate_scenario_windows(app_name, scenario, seed, tau_seconds=tau)
    active_replicas = cfg.min_replicas
    pending_ready: list[tuple[float, int]] = []  # (ready_time, target_replicas)

    p95_samples: list[float] = []
    sla_violations = 0
    total_shed = 0.0
    total_5xx = 0.0
    total_reqs = 0.0
    replica_secs = 0.0
    actual_mem_bs = 0.0
    mape_errors: list[float] = []
    conv_errors: list[float] = []
    conv_cycle: int | None = None
    scale_events = 0

    for idx, win in enumerate(windows):
        now_ts = (idx + 1) * tau

        # Apply any pods that finished booting
        still_booting: list[tuple[float, int]] = []
        for r_ts, target_rep in pending_ready:
            if now_ts >= r_ts:
                if target_rep > active_replicas:
                    active_replicas = target_rep
                    if use_ewma:
                        state = update_boot_latency_ewma(state, target_boot, gamma_boot=0.2)
                        scale_events += 1
            else:
                still_booting.append((r_ts, target_rep))
        pending_ready = still_booting
        boot_active = len(pending_ready) > 0

        true_cpu_demand = sum(
            true_w_cpu.get(rid, 0.001) * rps for rid, rps in win.route_rates_rps.items()
        )
        true_mem_demand = sum(
            true_w_mem.get(rid, 1024.0) * rps for rid, rps in win.route_rates_rps.items()
        )
        win_rps = sum(win.route_rates_rps.values())
        win_reqs = win_rps * tau
        total_reqs += win_reqs

        # Compute controller decision
        desired = active_replicas
        if use_cloudforge:
            state, dec = step_holt_controller(
                state, win, model_w_cpu, model_w_mem, auto_cfg, now_ts=now_ts
            )
            desired = dec.desired_replicas
            # Exclude 2*tau=10s warmup (idx < 2) and zero-demand from MAPE (Q-15, Q-37)
            if idx >= 2 and true_cpu_demand > 0.0:
                mape_errors.append(abs(dec.l_hat_cpu - true_cpu_demand) / true_cpu_demand)
        elif cfg.arm in {"Arm-B", "Arm-E"}:
            # Reactive HPA based on current CPU utilization
            util = true_cpu_demand / max(0.1, active_replicas * target_c_cpu)
            if util > cfg.hpa_threshold:
                scaled = math.ceil(active_replicas * util / cfg.hpa_threshold)
                desired = min(20, max(active_replicas + 1, scaled))
            elif util < cfg.hpa_threshold * 0.6 and active_replicas > cfg.min_replicas:
                desired = max(cfg.min_replicas, active_replicas - 1)
        elif cfg.arm == "Arm-C":
            # Reactive rate-threshold KEDA baseline (scales at 100 RPS/pod)
            desired = min(20, max(1, math.ceil(win_rps / 100.0)))

        if desired > active_replicas and not any(t >= desired for _, t in pending_ready):
            pending_ready.append((now_ts + target_boot, desired))
        elif desired < active_replicas:
            active_replicas = desired

        # Admission shedding & overload latency
        cap_cpu = active_replicas * target_c_cpu
        overload = true_cpu_demand / max(0.05, cap_cpu)
        if use_admission and boot_active and overload > 1.05:
            shed_frac = min(0.35, (overload - 1.0) * 0.45)
            shed_reqs = win_reqs * shed_frac
            total_shed += shed_reqs
            effective_overload = overload * (1.0 - shed_frac)
        else:
            effective_overload = overload

        # Latency model
        if effective_overload <= 0.85:
            p95 = 12.0 + 18.0 * effective_overload
        else:
            p95 = 28.0 + 95.0 * ((effective_overload - 0.85) ** 1.4)
        p95_samples.append(p95)
        if p95 > sla_ms:
            sla_violations += 1
        if effective_overload > 1.35:
            total_5xx += win_reqs * min(0.15, (effective_overload - 1.35) * 0.2)

        replica_secs += active_replicas * tau
        actual_mem_bs += (active_replicas * m_idle_bytes + true_mem_demand) * tau

        if use_ewma:
            raw_util = true_cpu_demand / max(0.1, active_replicas * target_c_cpu)
            obs_util = min(0.90, max(0.20, raw_util))
            pod_obs = [
                PodObservation(
                    pod_name=f"pod-{p}",
                    cpu_usage_cores=obs_util * target_c_cpu,
                    cpu_utilization=obs_util,
                    mem_working_set_bytes=int(0.5 * target_c_mem),
                    mem_utilization=0.5,
                )
                for p in range(active_replicas)
            ]
            state = update_capacity_ewma(state, pod_obs, gamma_cap=0.1)
            rel_err = abs(state.c_max_cpu_cores - target_c_cpu) / target_c_cpu
            conv_errors.append(rel_err)
            if conv_cycle is None and rel_err <= 0.05:
                conv_cycle = idx + 1

        _ = admission.status()

    p95_mean = sum(p95_samples) / len(p95_samples)
    p99_est = p95_mean * 1.35
    alloc_mem_bs = replica_secs * mem_request_bytes
    mem_eff = actual_mem_bs / alloc_mem_bs if alloc_mem_bs > 0 else 0.0

    return BenchmarkRunResult(
        run_id=f"{cfg.config_label}:{app_name}:{scenario}:seed{seed}",
        execution_mode="calibrated_simulation",
        arm=cfg.arm,
        config_label=cfg.config_label,
        app_name=app_name,
        scenario=scenario,
        seed=seed,
        p95_latency_ms=round(p95_mean, 3),
        p99_latency_ms=round(p99_est, 3),
        sla_violation_rate=round(sla_violations / len(windows), 4),
        shed_429_rate=round(total_shed / max(1.0, total_reqs), 4),
        error_5xx_rate=round(total_5xx / max(1.0, total_reqs), 4),
        allocated_mem_byte_seconds=round(alloc_mem_bs, 1),
        actual_mem_byte_seconds=round(actual_mem_bs, 1),
        mem_utilization_efficiency=round(mem_eff, 4),
        replica_seconds=round(replica_secs, 2),
        mape=round(sum(mape_errors) / len(mape_errors), 4) if mape_errors else 0.0,
        ewma_convergence_error=round(conv_errors[-1], 4) if conv_errors else 0.0,
        ewma_convergence_cycle=conv_cycle,
        reprofiled_routes_count=s3_reprofile_count,
    )


def run_480_campaign(benchmark_root: Path) -> list[BenchmarkRunResult]:
    """Execute the full 12 x 2 x 4 x 5 = 480-run evaluation matrix (Q-14 Rev 2)."""
    static_priors: dict[str, tuple[dict[str, float], dict[str, float]]] = {}
    s3_counts: dict[str, int] = {}

    for app_name in ("fastapi", "express"):
        analysis = analyze_repository_full(
            benchmark_root / f"{app_name}_app", framework_hint=app_name
        )
        static_priors[app_name] = (
            {r.route_id: r.w_cpu_static for r in analysis.routes},
            {r.route_id: r.w_mem_static for r in analysis.routes},
        )
        s3_counts[app_name] = verify_s3_selective_reprofiling(benchmark_root, app_name)

    results: list[BenchmarkRunResult] = []
    for cfg in EXPERIMENT_CONFIGS:
        for app_name in ("fastapi", "express"):
            w_cpu_s, w_mem_s = static_priors[app_name]
            for scenario in ("S1", "S2", "S3", "S4"):
                reprof = s3_counts[app_name] if scenario == "S3" else None
                for seed in _PAIRED_SEEDS:
                    results.append(
                        simulate_single_run(
                            cfg=cfg,
                            app_name=app_name,
                            scenario=scenario,
                            seed=seed,
                            static_w_cpu=w_cpu_s,
                            static_w_mem=w_mem_s,
                            s3_reprofile_count=reprof,
                        )
                    )
    return results
