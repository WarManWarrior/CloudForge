"""Deterministic simulation feeding CalibrationResult into the Holt controller."""

from __future__ import annotations

from cloudforge.autoscaler.holt import create_initial_state, step_holt_controller
from cloudforge.contracts.models import (
    AutoscalerConfig,
    CalibrationBounds,
    CalibrationResult,
    TelemetryWindow,
)


def test_calibration_result_to_holt_gradual_ramp_simulation() -> None:
    cal = CalibrationResult(
        app_name="sim-fastapi",
        framework="fastapi",
        delta_t_boot_seconds=15.0,
        route_ids=["fastapi:GET:/health", "fastapi:GET:/crypto"],
        w_cpu_cal={"fastapi:GET:/health": 0.0006, "fastapi:GET:/crypto": 0.009},
        w_mem_cal={"fastapi:GET:/health": 500.0, "fastapi:GET:/crypto": 4000.0},
        c_max_cpu_cores=1.0,
        c_max_mem_bytes=100_000_000,
        m_idle_bytes=30_000_000,
        m_peak_bytes=100_000_000,
        bounds=CalibrationBounds(
            c_max_cpu_cores=1.0,
            m_idle_bytes=30_000_000,
            m_peak_bytes=100_000_000,
            c_max_mem_bytes=80_500_000,
        ),
        ridge_lambda_cpu=1.0,
        ridge_lambda_mem=1.0,
        cpu_r2_diag=0.98,
        mem_r2_diag=0.90,
    )
    cfg = AutoscalerConfig(tau_seconds=5.0)
    state = create_initial_state(cal, current_replicas=1, now_ts=0.0)

    decisions = []
    # 12-tick gradual ramp: 10 -> 400 req/s on /crypto + /health
    for idx in range(1, 13):
        total_rps = 10.0 + (idx - 1) * 35.0
        win = TelemetryWindow(
            window_start_ts=(idx - 1) * 5.0,
            tau_seconds=5.0,
            route_rates_rps={
                "fastapi:GET:/health": 0.5 * total_rps,
                "fastapi:GET:/crypto": 0.5 * total_rps,
            },
        )
        state, dec = step_holt_controller(
            state, win, cal.w_cpu_cal, cal.w_mem_cal, cfg, now_ts=idx * 5.0
        )
        decisions.append(dec)

    assert decisions[0].action == "warmup"
    assert decisions[1].action == "warmup"
    assert decisions[2].action == "scale_up"
    assert decisions[-1].desired_replicas > decisions[2].desired_replicas
    assert decisions[-1].desired_replicas <= cfg.n_max
