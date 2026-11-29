"""Core Pydantic v2 contracts for Layer 0 (Sprint 1) and Stage 1."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FeatureTrace(BaseModel):
    """Extracted AST features used to compute static resource priors."""

    model_config = ConfigDict(frozen=True)

    loop_depth_weights: float = Field(ge=0.0, description="Sum of depth-weighted loop constructs")
    crypto_calls: int = Field(ge=0, description="Count of cryptographic/hashing calls")
    sync_serialization_calls: int = Field(
        ge=0, description="Count of synchronous JSON/model serialization calls"
    )
    collection_allocations: int = Field(
        ge=0, description="Count of explicit collection/buffer allocations"
    )
    file_buffer_reads: int = Field(ge=0, description="Count of file or buffer read operations")
    orm_materializations: int = Field(
        ge=0, description="Count of ORM query materializations"
    )
    call_graph_depth: int = Field(ge=0, description="Max local helper call depth traversed")
    zero_fill_allocations: int = Field(
        default=0, ge=0, description="Count of synchronous zero-filled buffer allocations"
    )


class RouteRecord(BaseModel):
    """Static route intelligence record owned by repository-intelligence."""

    model_config = ConfigDict(frozen=True)

    route_id: str = Field(..., description="Canonical identifier, e.g. 'fastapi:GET:/health'")
    framework: Literal["fastapi", "flask", "express"]
    method: str
    path: str
    handler_name: str
    source_file: str
    ast_hash: str = Field(..., min_length=64, max_length=64, description="Normalized SHA-256 hex")
    env_keys: list[str] = Field(default_factory=list)
    static_cpu_score: float = Field(ge=0.0)
    static_mem_score: float = Field(ge=0.0)
    w_cpu_static: float = Field(ge=0.0)
    w_mem_static: float = Field(ge=0.0)
    feature_trace: FeatureTrace


class CorpusRouteSpec(BaseModel):
    """Frozen specification entry for one route in the 20-route Sprint 1 corpus."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    framework: Literal["fastapi", "express"]
    method: str
    path: str
    complexity_tier: Literal["trivial", "light", "medium", "heavy_cpu", "heavy_mem"]
    description: str


class GateManifest(BaseModel):
    """Frozen Sprint 1 gate-input manifest owned by research-validation (Q-30)."""

    model_config = ConfigDict(frozen=True)

    manifest_version: str = "1.0.0"
    protocol_version: str = "sprint1-layer0-v1"
    spearman_alternative: Literal["two-sided"] = "two-sided"
    spearman_rho_threshold: float = 0.60
    p_value_threshold: float = 0.05
    n_routes: int = 20
    routes: list[CorpusRouteSpec]


class RawMeasurementRecord(BaseModel):
    """Empirical per-route cgroup v2 + k6 measurement owned by sandbox-profiler."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    framework: Literal["fastapi", "express"]
    method: str
    path: str
    container_id: str
    cgroup_controllers: list[str]
    duration_seconds: float = Field(gt=0.0)
    total_requests: int = Field(gt=0)
    http_error_count: int = Field(ge=0)
    usage_usec_delta: int = Field(ge=0)
    cpu_seconds_per_request: float = Field(ge=0.0)
    nr_throttled_delta: int = Field(ge=0)
    nr_periods_delta: int = Field(ge=0)
    m_idle_bytes: int = Field(ge=0)
    m_peak_bytes: int = Field(ge=0)
    mem_delta_peak_bytes: int = Field(ge=0)
    mem_byte_seconds_per_request: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    measured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FrameworkMetricSummary(BaseModel):
    """Diagnostic per-framework correlation summary."""

    model_config = ConfigDict(frozen=True)

    framework: Literal["fastapi", "express"]
    n_routes: int
    spearman_rho_cpu: float
    p_value_cpu: float
    spearman_rho_mem_diag: float
    p_value_mem_diag: float


class Sprint1GateResult(BaseModel):
    """Immutable Sprint 1 gate verdict solely produced by ml-calibration."""

    model_config = ConfigDict(frozen=True)

    producer: Literal["ml-calibration"] = "ml-calibration"
    protocol_version: str
    corpus_hash: str = Field(..., min_length=64, max_length=64)
    n_routes: int = Field(ge=2)
    spearman_rho_cpu: float
    p_value_cpu: float
    rho_threshold: float = 0.60
    p_threshold: float = 0.05
    passed: bool
    fallback_required: bool
    spearman_rho_mem_diag: float
    p_value_mem_diag: float
    per_framework_diagnostics: list[FrameworkMetricSummary]
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class HelperSubtreeRecord(BaseModel):
    """Normalized AST record for a local or cross-file helper function."""

    model_config = ConfigDict(frozen=True)

    symbol_id: str = Field(..., description="Canonical 'rel_path:func_name'")
    symbol_name: str
    source_file: str
    ast_hash: str = Field(..., min_length=64, max_length=64)
    called_symbols: list[str] = Field(default_factory=list)


class RepositoryAnalysisResult(BaseModel):
    """Full Stage 1 repository analysis output owned by repository-intelligence."""

    model_config = ConfigDict(frozen=True)

    commit_sha: str | None = None
    frameworks: list[str] = Field(default_factory=list)
    routes: list[RouteRecord] = Field(default_factory=list)
    helpers: dict[str, HelperSubtreeRecord] = Field(default_factory=dict)
    route_call_graphs: dict[str, list[str]] = Field(default_factory=dict)
    env_keys: list[str] = Field(default_factory=list)


class RouteDiffEntry(BaseModel):
    """Single route-level diff entry between two commits."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    change_type: Literal["added", "modified", "deleted", "downstream_changed"]
    old_hash: str | None = None
    new_hash: str | None = None
    changed_helpers: list[str] = Field(default_factory=list)


class AstDiffResult(BaseModel):
    """Commit-aware AST diff result driving selective re-profiling (Q-11)."""

    model_config = ConfigDict(frozen=True)

    base_commit: str | None = None
    target_commit: str | None = None
    entries: list[RouteDiffEntry] = Field(default_factory=list)
    reprofile_route_ids: list[str] = Field(default_factory=list)
    unchanged_route_ids: list[str] = Field(default_factory=list)


class CompilerConfig(BaseModel):
    """Configuration for Stage 2 artifact synthesis."""

    model_config = ConfigDict(frozen=True)

    app_name: str
    framework: Literal["fastapi", "flask", "express"]
    image_repo: str = "cloudforge/workload"
    image_tag: str = "latest"
    entrypoint: str = "app:app"
    port: int = 8000
    namespace: str = "default"
    secret_name: str | None = None
    replicas: int = 1
    read_only_root_fs: bool = True


class CalibrationBounds(BaseModel):
    """Stage 3 calibration bounds consumed by Phase 2 artifact synthesis."""

    model_config = ConfigDict(frozen=True)

    c_max_cpu_cores: float = Field(gt=0.0)
    m_idle_bytes: int = Field(ge=0)
    m_peak_bytes: int = Field(gt=0)
    c_max_mem_bytes: int = Field(gt=0)
    theta_safety: float = Field(default=0.75, gt=0.0, le=1.0)


class ResourceSpec(BaseModel):
    """Kubernetes container resource requests/limits (Shetty et al. CPU sizing)."""

    model_config = ConfigDict(frozen=True)

    cpu_request: str
    memory_request: str
    memory_limit: str
    cpu_limit: None = None


class Phase1Artifacts(BaseModel):
    """Phase 1 pre-calibration artifacts (Dockerfile + CI workflow)."""

    model_config = ConfigDict(frozen=True)

    framework: Literal["fastapi", "flask", "express"]
    dockerfile: str
    ci_workflow: str
    probe_path: str
    probe_warning: str | None = None
    env_keys: list[str] = Field(default_factory=list)


class CompiledArtifacts(BaseModel):
    """Full Phase 2 artifact bundle owned by artifact-compiler."""

    model_config = ConfigDict(frozen=True)

    framework: Literal["fastapi", "flask", "express"]
    dockerfile: str
    ci_workflow: str
    k8s_deployment: str
    k8s_service: str
    resources: ResourceSpec
    probe_path: str
    probe_warning: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    hadolint_passed: bool = False
    kubeconform_passed: bool = False


class OrthogonalStep(BaseModel):
    """Single orthogonal probing window specification (Stage 3a)."""

    model_config = ConfigDict(frozen=True)

    step_index: int = Field(ge=0)
    target_route_id: str
    target_vus: int = Field(ge=1)
    baseline_vus: int = Field(ge=0)
    duration_seconds: float = Field(gt=0.0)


class ObservationWindow(BaseModel):
    """Empirical cgroup v2 and k6 telemetry for one orthogonal window."""

    model_config = ConfigDict(frozen=True)

    step_index: int = Field(ge=0)
    route_rates_rps: dict[str, float]
    route_request_counts: dict[str, int]
    duration_seconds: float = Field(gt=0.0)
    usage_usec_delta: int = Field(ge=0)
    cpu_cores_observed: float = Field(ge=0.0)
    nr_throttled_delta: int = Field(ge=0)
    nr_periods_delta: int = Field(ge=0)
    throttle_ratio: float = Field(ge=0.0)
    m_idle_bytes: int = Field(ge=0)
    mem_samples_bytes: list[int] = Field(default_factory=list)
    m_peak_bytes: int = Field(ge=0)
    y_mem_byte_seconds: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    http_error_count: int = Field(ge=0)


class CapacityProbePoint(BaseModel):
    """Single CFS-quota capacity sweep observation (Q-05)."""

    model_config = ConfigDict(frozen=True)

    cfs_cpu_quota_cores: float = Field(gt=0.0)
    concurrency_vus: int = Field(ge=1)
    observed_cpu_cores: float = Field(ge=0.0)
    throttle_ratio: float = Field(ge=0.0)
    p95_latency_ms: float = Field(ge=0.0)
    baseline_p95_ms: float = Field(ge=0.0)
    m_peak_bytes: int = Field(ge=0)


class SandboxCalibrationDataset(BaseModel):
    """Stage 3a -> Stage 3b handoff contract consumed by ml-calibration."""

    model_config = ConfigDict(frozen=True)

    app_name: str
    framework: Literal["fastapi", "flask", "express"]
    probe_path: str
    delta_t_boot_seconds: float = Field(ge=0.0)
    route_ids: list[str]
    X_cpu_rates: list[list[float]]
    X_mem_counts: list[list[int]]
    y_cpu_cores: list[float]
    y_mem_byte_seconds: list[float]
    m_idle_bytes: int = Field(ge=0)
    m_peak_bytes: int = Field(ge=0)
    windows: list[ObservationWindow]
    capacity_probes: list[CapacityProbePoint]
    egress_isolation_verified: bool = False


class CalibrationResult(BaseModel):
    """Immutable Stage 3b calibration output solely produced by ml-calibration."""

    model_config = ConfigDict(frozen=True)

    producer: Literal["ml-calibration"] = "ml-calibration"
    app_name: str
    framework: Literal["fastapi", "flask", "express"]
    delta_t_boot_seconds: float = Field(ge=0.0)
    route_ids: list[str]
    w_cpu_cal: dict[str, float]
    w_mem_cal: dict[str, float]
    c_max_cpu_cores: float = Field(gt=0.0)
    c_max_mem_bytes: int = Field(gt=0)
    m_idle_bytes: int = Field(ge=0)
    m_peak_bytes: int = Field(gt=0)
    bounds: CalibrationBounds
    used_fallback_priors: bool = False
    ridge_lambda_cpu: float = Field(ge=0.0)
    ridge_lambda_mem: float = Field(ge=0.0)
    cpu_r2_diag: float
    mem_r2_diag: float


class AutoscalerConfig(BaseModel):
    """Frozen Day-One autoscaler parameters (DECISIONS.md §2, Q-28 Option 1)."""

    model_config = ConfigDict(frozen=True)

    alpha: float = Field(default=0.4, gt=0.0, lt=1.0)
    beta: float = Field(default=0.2, gt=0.0, lt=1.0)
    tau_seconds: float = Field(default=5.0, gt=0.0)
    gamma_boot: float = Field(default=0.2, gt=0.0, le=1.0)
    gamma_cap: float = Field(default=0.1, gt=0.0, le=1.0)
    theta_safety: float = Field(default=0.75, gt=0.0, le=1.0)
    n_min: int = Field(default=1, ge=1)
    n_max: int = Field(default=20, ge=1)
    scale_down_cooldown_seconds: float = Field(default=60.0, ge=0.0)
    w_cpu_uniform: float = Field(default=0.001, gt=0.0)
    w_mem_uniform: float = Field(default=1024.0, gt=0.0)


class TelemetryWindow(BaseModel):
    """Per-route arrival rate window over tau seconds."""

    model_config = ConfigDict(frozen=True)

    window_start_ts: float = Field(ge=0.0)
    tau_seconds: float = Field(gt=0.0)
    route_rates_rps: dict[str, float] = Field(default_factory=dict)
    unknown_route_rps: float = Field(default=0.0, ge=0.0)


class RuntimeAutoscalerState(BaseModel):
    """Typed Holt & EWMA runtime state (updatable by Sprint 7 Online EWMA)."""

    model_config = ConfigDict(frozen=True)

    tick: int = Field(default=0, ge=0)
    l_cpu: float = Field(default=0.0, ge=0.0)
    b_cpu: float = 0.0
    l_mem: float = Field(default=0.0, ge=0.0)
    b_mem: float = 0.0
    delta_t_boot_seconds: float = Field(ge=0.0)
    c_max_cpu_cores: float = Field(gt=0.0)
    c_max_mem_bytes: int = Field(gt=0)
    current_replicas: int = Field(ge=1)
    last_scale_timestamp: float = Field(default=0.0, ge=0.0)


class ScalingDecision(BaseModel):
    """Output of a single Holt + first-binding controller tick."""

    model_config = ConfigDict(frozen=True)

    tick: int = Field(ge=1)
    l_cpu: float = Field(ge=0.0)
    l_mem: float = Field(ge=0.0)
    l_hat_cpu: float = Field(ge=0.0)
    l_hat_mem: float = Field(ge=0.0)
    binding_resource: Literal["cpu", "mem"]
    raw_desired_replicas: int = Field(ge=1)
    desired_replicas: int = Field(ge=1)
    cooldown_active: bool
    action: Literal["scale_up", "scale_down", "hold", "warmup"]


class PodObservation(BaseModel):
    """Per-pod runtime cgroup/node telemetry for Online EWMA (Q-36)."""

    model_config = ConfigDict(frozen=True)

    pod_name: str
    cpu_usage_cores: float = Field(ge=0.0)
    cpu_utilization: float = Field(ge=0.0, le=1.0)
    mem_working_set_bytes: int = Field(ge=0)
    mem_utilization: float = Field(ge=0.0, le=1.0)


class AdmissionStatus(BaseModel):
    """Snapshot of boot-window concurrency admission control (Q-20, Q-33)."""

    model_config = ConfigDict(frozen=True)

    active_in_flight: int = Field(ge=0)
    concurrency_cap: int = Field(ge=1)
    boot_window_active: bool
    admitted_total: int = Field(ge=0)
    shed_total: int = Field(ge=0)


class NodeProfile(BaseModel):
    """K3s worker node profile for Scenario 4 portability (Q-19, Q-35)."""

    model_config = ConfigDict(frozen=True)

    name: str
    vcpu_count: int = Field(ge=1)
    memory_mb: int = Field(ge=256)
    throttled_disk: bool = False


class BenchmarkRunResult(BaseModel):
    """Single run record in the 480-run 7-arm evaluation matrix (Q-14, Q-37)."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    execution_mode: Literal["calibrated_simulation", "live_k3d"]
    arm: str
    config_label: str
    app_name: Literal["fastapi", "express"]
    scenario: Literal["S1", "S2", "S3", "S4"]
    seed: int
    p95_latency_ms: float = Field(ge=0.0)
    p99_latency_ms: float = Field(ge=0.0)
    sla_violation_rate: float = Field(ge=0.0, le=1.0)
    shed_429_rate: float = Field(ge=0.0, le=1.0)
    error_5xx_rate: float = Field(ge=0.0, le=1.0)
    allocated_mem_byte_seconds: float = Field(ge=0.0)
    actual_mem_byte_seconds: float = Field(ge=0.0)
    mem_utilization_efficiency: float = Field(ge=0.0)
    replica_seconds: float = Field(gt=0.0)
    mape: float = Field(ge=0.0)
    ewma_convergence_error: float = Field(ge=0.0)
    ewma_convergence_cycle: int | None = None
    reprofiled_routes_count: int | None = None


class ArmComparisonSummary(BaseModel):
    """Paired bootstrap + Holm-Bonferroni comparison summary (Q-15, Q-37)."""

    model_config = ConfigDict(frozen=True)

    baseline_arm: str
    metric: str
    mean_delta: float
    median_delta: float
    pct_improvement: float
    ci_95_low: float
    ci_95_high: float
    raw_p_value: float = Field(ge=0.0, le=1.0)
    holm_adjusted_p_value: float = Field(ge=0.0, le=1.0)
    n_paired_cells: int = Field(ge=1)
