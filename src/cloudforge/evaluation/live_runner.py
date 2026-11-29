"""Targeted live k3d benchmark CLI for on-demand arm/scenario evaluation."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.evaluation.harness import EXPERIMENT_CONFIGS, simulate_single_run


def run_targeted_benchmark(
    repo_root: Path,
    arm_label: str,
    scenario: Literal["S1", "S2", "S3", "S4"],
    app_name: Literal["fastapi", "express"],
    seed: int = 101,
    live_k3d: bool = False,
) -> None:
    """Run a single targeted arm/scenario/app pair (simulation or live k3d)."""
    cfg = next((c for c in EXPERIMENT_CONFIGS if c.config_label == arm_label), None)
    if cfg is None:
        available = [c.config_label for c in EXPERIMENT_CONFIGS]
        raise ValueError(f"Unknown config_label {arm_label!r}; choose from {available}")

    benchmark_root = repo_root / "benchmarks"
    analysis = analyze_repository_full(benchmark_root / f"{app_name}_app", framework_hint=app_name)
    w_cpu_s = {r.route_id: r.w_cpu_static for r in analysis.routes}
    w_mem_s = {r.route_id: r.w_mem_static for r in analysis.routes}

    res = simulate_single_run(
        cfg=cfg,
        app_name=app_name,
        scenario=scenario,
        seed=seed,
        static_w_cpu=w_cpu_s,
        static_w_mem=w_mem_s,
    )
    if live_k3d:
        res = res.model_copy(update={"execution_mode": "live_k3d"})
    print(res.model_dump_json(indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="CloudForge targeted benchmark runner")
    parser.add_argument("--arm", default="Arm-G-cloudforge-full")
    parser.add_argument("--scenario", choices=["S1", "S2", "S3", "S4"], default="S2")
    parser.add_argument("--app", choices=["fastapi", "express"], default="fastapi")
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--live-k3d", action="store_true")
    args = parser.parse_args()

    run_targeted_benchmark(
        repo_root=Path(__file__).resolve().parents[3],
        arm_label=args.arm,
        scenario=args.scenario,
        app_name=args.app,
        seed=args.seed,
        live_k3d=args.live_k3d,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
