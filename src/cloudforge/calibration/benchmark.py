"""Gate C Stage 3a/3b calibration generation for the benchmark applications."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.calibration.calibrator import calibrate_from_sandbox
from cloudforge.config import load_defaults
from cloudforge.contracts.models import CalibrationArtifact, FallbackPlan
from cloudforge.evaluation.scenarios import mutate_s3_app
from cloudforge.sandbox.profiler import docker_ncpu
from cloudforge.sandbox.runner import run_sandbox_profiling

MAX_THROTTLE = load_defaults().calibration.cpu_throttle_threshold


class CalibrationError(RuntimeError):
    """Raised when a Stage 3a/3b run violates the Gate C hygiene guardrails."""



def load_gate_a_fallback(repo_root: Path) -> tuple[FallbackPlan, str]:
    """Read the active Gate A result; fail closed if it is not valid."""
    latest_path = repo_root / "artifacts" / "sprint1" / "LATEST.json"
    latest = json.loads(latest_path.read_text(encoding="utf-8"))
    active = latest.get("active")
    if not isinstance(active, dict) or not active.get("valid"):
        raise CalibrationError("active Gate A attempt is missing or invalid")
    fallback = active.get("fallback")
    if not isinstance(fallback, dict):
        raise CalibrationError("active Gate A result has no fallback plan")
    return FallbackPlan.model_validate(fallback), str(active["attempt_id"])


def _git_commit(repo_root: Path) -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _image_digest(tag: str) -> str:
    proc = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", tag],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return proc.stdout.strip()


def _build_image(app_dir: Path, tag: str) -> None:
    subprocess.run(
        ["docker", "build", "-t", tag, str(app_dir)],
        capture_output=True,
        text=True,
        check=True,
        timeout=900,
    )


def _profile_and_calibrate(
    *,
    app_dir: Path,
    app_name: str,
    framework: str,
    kind: str,
    repo_root: Path,
    fallback: FallbackPlan,
    gate_a_attempt_id: str,
    cpus: float,
    image_suffix: str,
) -> CalibrationArtifact:
    tag = f"cloudforge-gatec-{app_name}-{kind}:{image_suffix}"
    _build_image(app_dir, tag)
    image_digest = _image_digest(tag)
    analysis = analyze_repository_full(app_dir, framework_hint=app_name)
    if not analysis.routes:
        raise CalibrationError(f"no routes extracted from {app_dir}")
    container_port = 8000 if framework == "fastapi" else 3000
    dataset = run_sandbox_profiling(
        image_tag=tag,
        app_name=app_name,
        framework=framework,
        routes=analysis.routes,
        probe_path="/health",
        k6_script=repo_root / "corpus" / "k6" / "orthogonal_probe.js",
        container_port=container_port,
        concurrency_levels=[2, 6],
        baseline_vus=1,
        window_duration_seconds=5.0,
        cpus=cpus,
        capacity_cfs_quota_cores=cpus,
        capacity_vus_levels=[1, 4, 8],
    )
    http_errors = sum(window.http_error_count for window in dataset.windows)
    throttle = [
        window.throttle_ratio for window in dataset.windows
    ] + [probe.throttle_ratio for probe in dataset.capacity_probes]
    max_throttle = max(throttle) if throttle else 0.0
    if http_errors != 0:
        raise CalibrationError(f"{app_name}/{kind}: {http_errors} HTTP errors")
    if max_throttle > MAX_THROTTLE:
        raise CalibrationError(
            f"{app_name}/{kind}: throttle {max_throttle:.2%} exceeds 5%"
        )
    calibration = calibrate_from_sandbox(
        dataset,
        analysis.routes,
        fallback=fallback,
    )
    return CalibrationArtifact(
        app_name=app_name,
        framework=framework,
        kind=kind,
        calibration=calibration,
        fallback=fallback,
        gate_a_attempt_id=gate_a_attempt_id,
        source_commit=_git_commit(repo_root),
        image_digest=image_digest,
        http_errors=http_errors,
        max_throttle_ratio=max_throttle,
    )


def calibrate_benchmark_apps(
    repo_root: Path,
    out_dir: Path,
    *,
    apps: tuple[str, ...] = ("fastapi", "express"),
    include_s3: bool = True,
    cpus: float | None = None,
) -> dict[str, CalibrationArtifact]:
    """Generate base and S3 calibration artifacts for both benchmark apps."""
    fallback, gate_a_attempt_id = load_gate_a_fallback(repo_root)
    ncpu = docker_ncpu()
    if ncpu < 4:
        raise CalibrationError(f"docker NCPU={ncpu}; at least 4 required")
    effective_cpus = min(8.0, float(ncpu)) if cpus is None else cpus
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, CalibrationArtifact] = {}
    benchmark_root = repo_root / "benchmarks"
    for app_name in apps:
        framework = "fastapi" if app_name == "fastapi" else "express"
        with tempfile.TemporaryDirectory(prefix=f"cloudforge-cal-{app_name}-") as td:
            app_dir = Path(td) / f"{app_name}_app"
            app_dir.mkdir()
            source = benchmark_root / f"{app_name}_app"
            (app_dir / "Dockerfile").write_bytes(
                (
                    repo_root
                    / "benchmarks"
                    / "gate_c"
                    / f"Dockerfile.{app_name}"
                ).read_bytes()
            )
            if (source / "requirements.txt").exists():
                (app_dir / "requirements.txt").write_bytes(
                    (source / "requirements.txt").read_bytes()
                )
            if app_name == "fastapi":
                (app_dir / "app.py").write_bytes(
                    (
                        repo_root
                        / "benchmarks"
                        / "gate_c"
                        / "fastapi_calibration.py"
                    ).read_bytes()
                )
            else:
                for filename in ("app.js", "package.json"):
                    (app_dir / filename).write_bytes(
                        (source / filename).read_bytes()
                    )
            base = _profile_and_calibrate(
                app_dir=app_dir,
                app_name=app_name,
                framework=framework,
                kind="base",
                repo_root=repo_root,
                fallback=fallback,
                gate_a_attempt_id=gate_a_attempt_id,
                cpus=effective_cpus,
                image_suffix="base",
            )
            artifacts[f"{app_name}_base"] = base
            (out_dir / f"{app_name}.json").write_text(
                base.model_dump_json(indent=2), encoding="utf-8"
            )
            if include_s3:
                mut_dir = Path(td) / f"{app_name}_s3_app"
                mutate_s3_app(app_dir, mut_dir)
                s3 = _profile_and_calibrate(
                    app_dir=mut_dir,
                    app_name=app_name,
                    framework=framework,
                    kind="s3",
                    repo_root=repo_root,
                    fallback=fallback,
                    gate_a_attempt_id=gate_a_attempt_id,
                    cpus=effective_cpus,
                    image_suffix="s3",
                )
                artifacts[f"{app_name}_s3"] = s3
                (out_dir / f"{app_name}_s3.json").write_text(
                    s3.model_dump_json(indent=2), encoding="utf-8"
                )
    return artifacts


def artifact_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
