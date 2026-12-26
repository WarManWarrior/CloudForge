"""Stage 3b Prior-Centered Residual Ridge Calibrator (ml-calibration ownership)."""

from __future__ import annotations

import hashlib
import json
import math
import warnings

import numpy as np
from sklearn.linear_model import Ridge

from cloudforge.config import load_defaults
from cloudforge.contracts.models import (
    CalibrationBounds,
    CalibrationResult,
    CapacityProbePoint,
    FallbackPlan,
    RouteRecord,
    SandboxCalibrationDataset,
    Sprint1GateResult,
)
from cloudforge.sandbox.schedule import check_matrix_identifiability


def _solve_residual_ridge(
    x_mat: np.ndarray,
    y_vec: np.ndarray,
    w_prior: np.ndarray,
    ridge_lambda: float,
    epsilon: float,
) -> tuple[np.ndarray, float]:
    """Solve Δw* = argmin ||X(w_static + Δw) - y||_2^2 + λ||Δw||_2^2, return (w_cal, r2)."""
    residual = y_vec - (x_mat @ w_prior)
    model = Ridge(alpha=ridge_lambda, fit_intercept=False, solver="auto")
    model.fit(x_mat, residual)
    delta_w = np.asarray(model.coef_, dtype=float)
    w_cal = np.maximum(epsilon, w_prior + delta_w)

    y_pred = x_mat @ w_cal
    ss_res = float(np.sum((y_vec - y_pred) ** 2))
    ss_tot = float(np.sum((y_vec - np.mean(y_vec)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0.0 else 1.0
    return w_cal, r2


def _held_out_error(
    x_mat: np.ndarray,
    y_vec: np.ndarray,
    w_prior: np.ndarray,
    ridge_lambda: float,
    epsilon: float,
) -> float:
    """Root mean square error when each window is predicted from the other windows."""

    errors: list[float] = []
    for index in range(len(y_vec)):
        keep = np.arange(len(y_vec)) != index
        weights, _ = _solve_residual_ridge(
            x_mat[keep], y_vec[keep], w_prior, ridge_lambda, epsilon
        )
        errors.append(float(y_vec[index] - x_mat[index] @ weights))
    return float(np.sqrt(np.mean(np.square(errors))))


def choose_priors(
    dataset: SandboxCalibrationDataset, routes: list[RouteRecord]
) -> FallbackPlan:
    """Pick AST or uniform starting weights from this app's own measurements.

    The Gate A study compares AST scores with a fixed set of benchmark apps. It says
    nothing about how well they describe the app in front of us, which has just been
    measured. So each dimension uses the AST weights unless they predict windows left
    out of the fit worse than equal weights do.
    """

    defaults = load_defaults().calibration
    route_by_id = {route.route_id: route for route in routes}
    known = [route_by_id.get(route_id) for route_id in dataset.route_ids]
    records = [route for route in known if route is not None and route.prior_kind == "ast"]
    if len(records) != len(known):
        reason = "code analysis has no cost estimate for this framework's routes"
        return FallbackPlan(cpu=True, memory=True, cpu_reason=reason, memory_reason=reason)
    if len(dataset.y_cpu_cores) < 3:
        reason = "too few sandbox windows to check the estimates"
        return FallbackPlan(cpu=True, memory=True, cpu_reason=reason, memory_reason=reason)

    def compare(
        x_rows: list, y_rows: list, ast: list[float], uniform: float, lam: float, eps: float
    ) -> tuple[bool, str]:
        x_mat, y_vec = np.asarray(x_rows, dtype=float), np.asarray(y_rows, dtype=float)
        ast_error = _held_out_error(x_mat, y_vec, np.asarray(ast, dtype=float), lam, eps)
        flat_error = _held_out_error(
            x_mat, y_vec, np.full(len(ast), uniform, dtype=float), lam, eps
        )
        return (
            ast_error > flat_error,
            f"held-out error {ast_error:.4g} with code estimates, "
            f"{flat_error:.4g} with equal weights",
        )

    cpu, cpu_reason = compare(
        dataset.X_cpu_rates,
        dataset.y_cpu_cores,
        [route.w_cpu_static for route in records],
        defaults.w_cpu_uniform,
        defaults.ridge_lambda_cpu,
        defaults.epsilon_cpu,
    )
    memory, memory_reason = compare(
        dataset.X_mem_counts,
        dataset.y_mem_byte_seconds,
        [route.w_mem_static for route in records],
        defaults.w_mem_uniform,
        defaults.ridge_lambda_mem,
        defaults.epsilon_mem,
    )
    return FallbackPlan(
        cpu=cpu, memory=memory, cpu_reason=cpu_reason, memory_reason=memory_reason
    )


def derive_c_max_cpu(
    probes: list[CapacityProbePoint],
    throttle_threshold: float | None = None,
    latency_multiplier: float | None = None,
) -> float:
    """Derive C_max,cpu from CFS-quota capacity probes (ALGORITHM_SPECIFICATION §7)."""
    if throttle_threshold is None:
        throttle_threshold = load_defaults().calibration.cpu_throttle_threshold
    if latency_multiplier is None:
        latency_multiplier = load_defaults().calibration.cpu_latency_multiplier
    if not probes:
        raise ValueError("Cannot derive C_max,cpu from empty capacity_probes")

    ordered = sorted(probes, key=lambda p: p.concurrency_vus)
    safe_rates = [
        p.observed_cpu_cores
        for p in ordered
        if p.throttle_ratio <= throttle_threshold
        and p.p95_latency_ms <= latency_multiplier * max(p.baseline_p95_ms, 1e-6)
    ]
    c_max = max(safe_rates) if safe_rates else ordered[0].observed_cpu_cores
    if c_max <= 0.0:
        raise ValueError(f"Derived non-positive C_max,cpu={c_max}; calibration rejected")
    return float(c_max)


def calibrate_from_sandbox(
    dataset: SandboxCalibrationDataset,
    routes: list[RouteRecord],
    *,
    used_fallback_priors: bool = False,
    fallback: FallbackPlan | None = None,
    gate_result: Sprint1GateResult | None = None,
    w_cpu_uniform: float | None = None,
    w_mem_uniform: float | None = None,
    ridge_lambda_cpu: float | None = None,
    ridge_lambda_mem: float | None = None,
    epsilon_cpu: float | None = None,
    epsilon_mem: float | None = None,
    theta_safety: float | None = None,
    throttle_threshold: float | None = None,
    latency_multiplier: float | None = None,
) -> CalibrationResult:
    """Run Prior-Centered Residual Ridge Regression and derive Kubernetes bounds."""
    defaults = load_defaults().calibration
    autoscaling = load_defaults().autoscaling
    if w_cpu_uniform is None:
        w_cpu_uniform = defaults.w_cpu_uniform
    if w_mem_uniform is None:
        w_mem_uniform = defaults.w_mem_uniform
    if ridge_lambda_cpu is None:
        ridge_lambda_cpu = defaults.ridge_lambda_cpu
    if ridge_lambda_mem is None:
        ridge_lambda_mem = defaults.ridge_lambda_mem
    if epsilon_cpu is None:
        epsilon_cpu = defaults.epsilon_cpu
    if epsilon_mem is None:
        epsilon_mem = defaults.epsilon_mem
    if theta_safety is None:
        theta_safety = autoscaling.theta_safety
    if throttle_threshold is None:
        throttle_threshold = defaults.cpu_throttle_threshold
    if latency_multiplier is None:
        latency_multiplier = defaults.cpu_latency_multiplier
    if gate_result is not None:
        if not gate_result.valid:
            raise ValueError("Sprint 1 gate attempt is invalid; re-run the gate")
        fallback = gate_result.fallback
    if fallback is None:
        fallback = FallbackPlan(cpu=used_fallback_priors, memory=used_fallback_priors)

    route_by_id = {r.route_id: r for r in routes}
    if not fallback.cpu:
        missing_cpu = [rid for rid in dataset.route_ids if rid not in route_by_id]
        if missing_cpu:
            raise ValueError(f"Missing RouteRecord CPU priors for route_ids: {missing_cpu}")
    if not fallback.memory:
        missing_mem = [rid for rid in dataset.route_ids if rid not in route_by_id]
        if missing_mem:
            raise ValueError(f"Missing RouteRecord memory priors for route_ids: {missing_mem}")

    if fallback.cpu:
        w_cpu_prior = np.full(len(dataset.route_ids), w_cpu_uniform, dtype=float)
    else:
        # Explicitly use unit-aligned priors (CPU-s/req), never raw scores.
        w_cpu_prior = np.array(
            [route_by_id[rid].w_cpu_static for rid in dataset.route_ids], dtype=float
        )
    if fallback.memory:
        w_mem_prior = np.full(len(dataset.route_ids), w_mem_uniform, dtype=float)
    else:
        w_mem_prior = np.array(
            [route_by_id[rid].w_mem_static for rid in dataset.route_ids], dtype=float
        )

    x_cpu = np.asarray(dataset.X_cpu_rates, dtype=float)
    y_cpu = np.asarray(dataset.y_cpu_cores, dtype=float)
    x_mem = np.asarray(dataset.X_mem_counts, dtype=float)
    y_mem = np.asarray(dataset.y_mem_byte_seconds, dtype=float)

    rank_cpu, cond_cpu, ok_cpu = check_matrix_identifiability(dataset.X_cpu_rates)
    if not ok_cpu:
        warnings.warn(
            f"Ill-conditioned X_cpu_rates (rank={rank_cpu}, cond={cond_cpu:.2f}); "
            "residual ridge will shrink toward static priors.",
            RuntimeWarning,
            stacklevel=2,
        )

    w_cpu_cal_arr, cpu_r2 = _solve_residual_ridge(
        x_cpu, y_cpu, w_cpu_prior, ridge_lambda_cpu, epsilon_cpu
    )
    w_mem_cal_arr, mem_r2 = _solve_residual_ridge(
        x_mem, y_mem, w_mem_prior, ridge_lambda_mem, epsilon_mem
    )

    c_max_cpu = derive_c_max_cpu(
        dataset.capacity_probes,
        throttle_threshold=throttle_threshold,
        latency_multiplier=latency_multiplier,
    )

    m_idle = dataset.m_idle_bytes
    m_peak = max(dataset.m_peak_bytes, m_idle + 1)
    c_max_mem = max(1, math.ceil(defaults.memory_request_headroom * (m_peak - m_idle)))

    bounds = CalibrationBounds(
        c_max_cpu_cores=c_max_cpu,
        m_idle_bytes=m_idle,
        m_peak_bytes=m_peak,
        c_max_mem_bytes=c_max_mem,
        theta_safety=theta_safety,
        delta_t_boot_seconds=dataset.delta_t_boot_seconds,
        app_name=dataset.app_name,
        framework=dataset.framework,
    )

    result = CalibrationResult(
        app_name=dataset.app_name,
        framework=dataset.framework,
        delta_t_boot_seconds=dataset.delta_t_boot_seconds,
        route_ids=list(dataset.route_ids),
        w_cpu_cal={
            rid: float(val) for rid, val in zip(dataset.route_ids, w_cpu_cal_arr, strict=True)
        },
        w_mem_cal={
            rid: float(val) for rid, val in zip(dataset.route_ids, w_mem_cal_arr, strict=True)
        },
        c_max_cpu_cores=c_max_cpu,
        c_max_mem_bytes=c_max_mem,
        m_idle_bytes=m_idle,
        m_peak_bytes=m_peak,
        bounds=bounds,
        used_fallback_priors=fallback.cpu or fallback.memory,
        used_fallback_cpu=fallback.cpu,
        used_fallback_mem=fallback.memory,
        cpu_prior_reason=fallback.cpu_reason,
        mem_prior_reason=fallback.memory_reason,
        ridge_lambda_cpu=ridge_lambda_cpu,
        ridge_lambda_mem=ridge_lambda_mem,
        cpu_r2_diag=cpu_r2,
        mem_r2_diag=mem_r2,
    )
    canonical = result.model_dump(mode="json")
    bounds_payload = canonical.get("bounds")
    if isinstance(bounds_payload, dict):
        bounds_payload.pop("calibration_id", None)
        bounds_payload.pop("artifact_sha256", None)
    artifact_sha256 = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    calibration_id = f"cal-{artifact_sha256[:16]}"
    bounds = bounds.model_copy(
        update={
            "calibration_id": calibration_id,
            "artifact_sha256": artifact_sha256,
        }
    )
    return result.model_copy(update={"bounds": bounds})
