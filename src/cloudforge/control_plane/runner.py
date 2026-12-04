"""Unexposed runner service and API-to-runner HTTP client.

Only the runner container receives Docker access. It never opens the SQLite
database; the API owns persistence and sends work over the internal network with
a shared token.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig
from cloudforge.control_plane.settings import Settings


class RunnerRequest(BaseModel):
    run_id: str
    project_id: str
    owner_id: str
    repo_path: str
    repo_url: str
    framework: Literal["fastapi", "flask", "express"]
    mode: Literal["simulation", "real"] = "simulation"


class RunnerArtifact(BaseModel):
    name: str
    content: str
    media_type: str


class RunnerGateEvidence(BaseModel):
    gate: str
    content: str
    execution_mode: str
    metric_source: str


class RunnerResult(BaseModel):
    status: Literal["completed", "failed"] = "completed"
    stage: str = "complete"
    execution_mode: Literal["calibrated_simulation", "live_k3d"] = "calibrated_simulation"
    metric_source: Literal["simulated_samples", "live_k6_prometheus_cgroup"] = "simulated_samples"
    artifacts: list[RunnerArtifact] = Field(default_factory=list)
    gate_evidence: list[RunnerGateEvidence] = Field(default_factory=list)
    error_id: str | None = None


class RunnerError(RuntimeError):
    pass


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _default_bounds() -> CalibrationBounds:
    mib = 1024 * 1024
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * mib,
        m_peak_bytes=128 * mib,
        c_max_mem_bytes=111 * mib,
    )


def _artifact(name: str, content: str) -> RunnerArtifact:
    media = "application/json" if name.endswith(".json") else "text/plain"
    return RunnerArtifact(name=name, content=content, media_type=media)


def execute_pipeline(settings: Settings, request: RunnerRequest) -> RunnerResult:
    """Execute Stage 1 -> 2 -> (3a/3b) -> 2 in the isolated runner."""
    repo_path = Path(request.repo_path)
    workspace_root = Path(settings.workspace_root).resolve()
    resolved_repo = repo_path.resolve()
    if workspace_root not in resolved_repo.parents:
        raise RunnerError("repository path escapes the runner workspace")
    if not resolved_repo.is_dir():
        raise RunnerError("repository workspace is missing")
    repo_path = resolved_repo
    from cloudforge.ast_intel.scorer import analyze_repository_full

    analysis = analyze_repository_full(repo_path, framework_hint=request.framework)
    entrypoint = "app.js" if request.framework == "express" else "app:app"
    port = 3000 if request.framework == "express" else 8000
    config = CompilerConfig(
        app_name=f"run-{request.run_id[:8]}",
        framework=request.framework,
        entrypoint=entrypoint,
        port=port,
    )
    phase1 = compile_phase1(analysis, config, validate=False)
    if request.mode == "real":
        compiled = _run_real_pipeline(repo_path, analysis, phase1, config, request)
        execution_mode = "calibrated_simulation"
        metric_source = "simulated_samples"
    else:
        compiled = compile_phase2(
            analysis, _default_bounds(), config, validate=False, phase1=phase1
        )
        execution_mode = "calibrated_simulation"
        metric_source = "simulated_samples"
    artifacts = [
        _artifact("Dockerfile", compiled.dockerfile),
        _artifact(".dockerignore", compiled.dockerignore),
        _artifact("ci.yml", compiled.ci_workflow),
        _artifact("deployment.yaml", compiled.k8s_deployment),
        _artifact("service.yaml", compiled.k8s_service),
    ]
    if compiled.k8s_configmap:
        artifacts.append(_artifact("configmap.yaml", compiled.k8s_configmap))
    if compiled.k8s_secret:
        artifacts.append(_artifact("secret.yaml", compiled.k8s_secret))
    evidence = _load_gate_evidence(settings)
    evidence.append(
        RunnerGateEvidence(
            gate="C",
            content=json.dumps(
                {
                    "execution_mode": execution_mode,
                    "metric_source": metric_source,
                    "artifacts": [artifact.name for artifact in artifacts],
                },
                sort_keys=True,
            ),
            execution_mode=execution_mode,
            metric_source=metric_source,
        )
    )
    return RunnerResult(
        artifacts=artifacts,
        gate_evidence=evidence,
        execution_mode=execution_mode,  # type: ignore[arg-type]
        metric_source=metric_source,  # type: ignore[arg-type]
    )


def _run_real_pipeline(repo_path: Path, analysis, phase1, config, request) -> Any:
    """Real Stage 3a/3b/2 path; requires Docker/cgroups on the runner host."""
    from cloudforge.calibration.calibrator import calibrate_from_sandbox
    from cloudforge.sandbox.runner import run_sandbox_profiling

    image_tag = f"cloudforge-run-{request.run_id[:8]}"
    dockerfile = repo_path / "Dockerfile.cloudforge"
    dockerfile.write_text(phase1.dockerfile, encoding="utf-8")
    try:
        subprocess.run(
            ["docker", "build", "-t", image_tag, "-f", str(dockerfile), str(repo_path)],
            capture_output=True,
            text=True,
            timeout=600,
            check=True,
        )
        dataset = run_sandbox_profiling(
            image_tag=image_tag,
            app_name=config.app_name,
            framework=config.framework,
            routes=analysis.routes,
            probe_path=phase1.probe_path,
            k6_script=_repo_root() / "corpus" / "k6" / "orthogonal_probe.js",
            container_port=config.port,
            concurrency_levels=[2, 5],
            baseline_vus=1,
            window_duration_seconds=3.0,
            capacity_cfs_quota_cores=1.0,
            capacity_vus_levels=[1, 4],
        )
        calibration = calibrate_from_sandbox(dataset, analysis.routes)
        return compile_phase2(
            analysis, calibration.bounds, config, validate=False, phase1=phase1
        )
    finally:
        subprocess.run(
            ["docker", "image", "rm", "-f", image_tag],
            capture_output=True,
            text=True,
        )


def _load_gate_evidence(settings: Settings) -> list[RunnerGateEvidence]:
    evidence: list[RunnerGateEvidence] = []
    root = Path(settings.evidence_root)
    latest = root / "sprint1" / "LATEST.json"
    if latest.exists():
        evidence.append(
            RunnerGateEvidence(
                gate="A",
                content=latest.read_text(encoding="utf-8"),
                execution_mode="calibrated_simulation",
                metric_source="simulated_samples",
            )
        )
    gate_b = root / "gate_b" / "run.json"
    if gate_b.exists():
        evidence.append(
            RunnerGateEvidence(
                gate="B",
                content=gate_b.read_text(encoding="utf-8"),
                execution_mode="live_k3d",
                metric_source="live_k6_prometheus_cgroup",
            )
        )
    return evidence


def sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class HttpRunnerClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.Client(timeout=180.0)

    def start_run(self, request: RunnerRequest) -> RunnerResult:
        response = self._client.post(
            f"{self._settings.runner_url}/internal/runs",
            headers={
                self._settings.runner_token_header: self._settings.runner_token_value()
            },
            json=request.model_dump(),
        )
        response.raise_for_status()
        return RunnerResult.model_validate(response.json())


def create_runner_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="CloudForge Runner", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/internal/runs", response_model=RunnerResult)
    def start_run(
        request: RunnerRequest,
        token: str | None = Header(default=None, alias=settings.runner_token_header),
    ) -> RunnerResult:
        import secrets

        expected = settings.runner_token_value()
        if not token or not secrets.compare_digest(expected, token):
            raise HTTPException(status_code=401, detail="Unauthorized")
        try:
            return execute_pipeline(settings, request)
        except Exception as exc:
            raise HTTPException(status_code=500, detail="runner pipeline failed") from exc

    return app


def create_runner_app_from_env() -> FastAPI:
    return create_runner_app(Settings.from_env())
