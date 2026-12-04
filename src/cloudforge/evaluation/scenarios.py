"""Traffic scenarios S1-S4 and Stage 1 S3 AST-diff verification (research-validation)."""

from __future__ import annotations

import random
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from cloudforge.ast_intel.diff_engine import diff_analyses
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.contracts.models import TelemetryWindow


def mutate_s3_app(source: Path, dest: Path) -> None:
    """Copy a benchmark app and apply the pre-registered O(n^2) /matrix mutation."""
    shutil.copytree(source, dest)
    if (dest / "app.py").exists():
        src_file = dest / "app.py"
        text = src_file.read_text(encoding="utf-8")
        text = text.replace(
            "mat = [[(i * 17 + j * 31) % 997 for j in range(40)] for i in range(40)]",
            "mat = [[sum((i * k + j) % 997 for k in range(80)) "
            "for j in range(80)] for i in range(80)]",
        )
        src_file.write_text(text, encoding="utf-8")
    else:
        src_file = dest / "app.js"
        text = src_file.read_text(encoding="utf-8")
        text = text.replace(
            "for (let j = 0; j < 40; j += 1) {",
            "for (let j = 0; j < 80; j += 1) { "
            "for (let k = 0; k < 40; k += 1) { row.push(k); }",
        )
        src_file.write_text(text, encoding="utf-8")


def verify_s3_selective_reprofiling(
    benchmark_root: Path, app_name: Literal["fastapi", "express"]
) -> int:
    """Mutate `/matrix` to O(n^2) in a temp copy and run Stage 1 diff_analyses."""
    app_dir = benchmark_root / f"{app_name}_app"
    base_analysis = analyze_repository_full(app_dir, commit_sha="s3-base", framework_hint=app_name)

    with tempfile.TemporaryDirectory() as td:
        mut_dir = Path(td) / f"{app_name}_app"
        mutate_s3_app(app_dir, mut_dir)
        mut_analysis = analyze_repository_full(
            mut_dir, commit_sha="s3-mutated", framework_hint=app_name
        )

    diff = diff_analyses(base_analysis, mut_analysis)
    return len(diff.reprofile_route_ids)


def generate_scenario_windows(
    app_name: Literal["fastapi", "express"],
    scenario: Literal["S1", "S2", "S3", "S4"],
    seed: int,
    tau_seconds: float = 5.0,
) -> list[TelemetryWindow]:
    """Generate 16 tau-second TelemetryWindows for S1-S4 with paired-seed jitter."""
    rng = random.Random(seed)
    r_health = f"{app_name}:GET:/health"
    r_pbkdf2 = f"{app_name}:GET:/pbkdf2"
    r_matrix = f"{app_name}:GET:/matrix"
    r_buffer = f"{app_name}:GET:/buffer"

    windows: list[TelemetryWindow] = []
    for tick in range(16):
        jitter = rng.uniform(0.95, 1.05)
        if scenario == "S1":
            # Gradual heavy-route ramp: 10 -> 400 req/s over 60 s (12 ticks), then hold
            frac = min(1.0, tick / 11.0)
            total = (10.0 + frac * 390.0) * jitter
            rates = {
                r_health: 0.20 * total,
                r_pbkdf2: 0.50 * total,
                r_matrix: 0.20 * total,
                r_buffer: 0.10 * total,
            }
        elif scenario == "S2":
            # Bimodal mix shift at constant 200 req/s (90% light -> 80% heavy at tick 6)
            total = 200.0 * jitter
            if tick < 6:
                rates = {
                    r_health: 0.90 * total,
                    r_pbkdf2: 0.05 * total,
                    r_matrix: 0.03 * total,
                    r_buffer: 0.02 * total,
                }
            else:
                rates = {
                    r_health: 0.20 * total,
                    r_pbkdf2: 0.50 * total,
                    r_matrix: 0.15 * total,
                    r_buffer: 0.15 * total,
                }
        elif scenario == "S3":
            # Post-commit O(n^2) /matrix mutation surge starting at tick 5
            total = (120.0 if tick < 5 else 260.0) * jitter
            rates = {
                r_health: 0.30 * total,
                r_pbkdf2: 0.20 * total,
                r_matrix: 0.40 * total,
                r_buffer: 0.10 * total,
            }
        else:
            # S4: Cross-node hardware transfer (Node B -> Node A) under steady/ramping load
            total = (100.0 + min(1.0, tick / 10.0) * 180.0) * jitter
            rates = {
                r_health: 0.30 * total,
                r_pbkdf2: 0.40 * total,
                r_matrix: 0.20 * total,
                r_buffer: 0.10 * total,
            }

        windows.append(
            TelemetryWindow(
                window_start_ts=tick * tau_seconds,
                tau_seconds=tau_seconds,
                route_rates_rps=rates,
            )
        )
    return windows
