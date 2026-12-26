"""Core Pydantic v2 contracts for Layer 0 (Sprint 1) and Stage 1."""

from __future__ import annotations

import ipaddress
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cloudforge.config import load_defaults
from cloudforge.sanitize import (
    validate_dns_label,
    validate_entrypoint,
    validate_env_keys,
    validate_image_repo,
    validate_image_tag,
    validate_port,
    validate_replicas,
)

# Versioned analyzer/scorer identity. Bump either constant whenever extraction
# or scoring behaviour changes; the Sprint 1 gate and AST diff use them to
# invalidate stale prior artifacts.
ANALYZER_VERSION = "2"
SCORER_VERSION = "2"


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
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
    ]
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
    analyzer_version: str
    scorer_version: str
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    discovery_source: Literal[
        "ast_full",
        "framework_introspection",
        "framework_filesystem",
        "tree_sitter_partial",
        "openapi",
        "health_probe",
        "user_k6",
        "uniform",
    ] = "ast_full"
    prior_kind: Literal["ast", "uniform_prior"] = "ast"
    w_cpu_uniform: float | None = None
    w_mem_uniform: float | None = None


class CorpusRouteSpec(BaseModel):
    """Frozen specification entry for one route in the 20-route Sprint 1 corpus."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
    method: str
    path: str
    complexity_tier: Literal["trivial", "light", "medium", "heavy_cpu", "heavy_mem"]
    description: str


class GateManifest(BaseModel):
    """Frozen Sprint 1 gate-input manifest owned by research-validation (Q-30)."""

    model_config = ConfigDict(frozen=True)

    manifest_version: str = "1.0.0"
    protocol_version: str = "sprint1-layer0-v2"
    spearman_alternative: Literal["two-sided"] = "two-sided"
    spearman_rho_threshold: float = 0.60
    p_value_threshold: float = 0.05
    n_routes: int = 20
    routes: list[CorpusRouteSpec]


class RawMeasurementRecord(BaseModel):
    """Empirical per-route cgroup v2 + k6 measurement owned by sandbox-profiler."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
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
    attempt_id: str = Field(min_length=1)
    repetition: int = Field(ge=0)
    vus: int = Field(ge=1)
    configured_duration_seconds: float = Field(gt=0.0)
    k6_script_sha256: str = Field(min_length=64, max_length=64)
    image_digest: str = Field(min_length=1)
    host: str = Field(min_length=1)
    kernel: str = Field(min_length=1)
    measured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class FrameworkMetricSummary(BaseModel):
    """Diagnostic per-framework correlation summary."""

    model_config = ConfigDict(frozen=True)

    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
    n_routes: int
    spearman_rho_cpu: float
    p_value_cpu: float
    ci_low: float
    ci_high: float
    p_value_threshold: float
    spearman_rho_mem_diag: float
    p_value_mem_diag: float


class FallbackPlan(BaseModel):
    """Per-dimension fallback decision produced by the Sprint 1 gate."""

    model_config = ConfigDict(frozen=True)

    cpu: bool = False
    memory: bool = False
    cpu_reason: str | None = None
    memory_reason: str | None = None


class AttemptMetadata(BaseModel):
    """Immutable provenance for one Sprint 1 gate attempt."""

    model_config = ConfigDict(frozen=True)

    attempt_id: str
    cycle: Literal[1, 2]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    git_commit: str
    git_dirty: bool
    branch: str
    python_version: str
    host: str
    kernel: str
    docker_version: str
    k6_version: str
    analyzer_version: str
    scorer_version: str
    manifest_sha256: str
    corpus_sources_sha256: str
    k6_script_sha256: str
    repetitions: int
    warmup_repetitions: int = Field(default=1, ge=0)
    vus: int
    cpu_cap: float
    duration_seconds: float
    image_digests: list[str]


class Sprint1GateResult(BaseModel):
    """Immutable Sprint 1 gate verdict solely produced by ml-calibration."""

    model_config = ConfigDict(frozen=True)

    producer: Literal["ml-calibration"] = "ml-calibration"
    protocol_version: str
    attempt_id: str
    git_commit: str
    analyzer_version: str
    scorer_version: str
    corpus_hash: str = Field(..., min_length=64, max_length=64)
    manifest_sha256: str = Field(..., min_length=64, max_length=64)
    corpus_sources_sha256: str = Field(..., min_length=64, max_length=64)
    static_routes_sha256: str = Field(..., min_length=64, max_length=64)
    raw_measurements_sha256: str = Field(..., min_length=64, max_length=64)
    n_routes: int = Field(ge=2)
    repetitions: int = Field(ge=1)
    spearman_rho_cpu: float
    p_value_cpu: float
    p_value_cpu_rho0: float
    ci_low: float
    ci_high: float
    rho_threshold: float = 0.60
    p_threshold: float = 0.05
    cpu_passed: bool
    memory_passed: bool
    fragile: bool
    passed: bool
    fallback_required: bool
    fallback: FallbackPlan
    valid: bool
    failure_reasons: list[str] = Field(default_factory=list)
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
    analyzer_version: str
    scorer_version: str
    adapter_versions: dict[str, str] = Field(default_factory=dict)
    discovery_sources: dict[str, str] = Field(default_factory=dict)
    partial_discovery: bool = False


class RouteDiffEntry(BaseModel):
    """Single route-level diff entry between two commits."""

    model_config = ConfigDict(frozen=True)

    route_id: str
    change_type: Literal["added", "modified", "deleted", "downstream_changed"]
    old_hash: str | None = None
    new_hash: str | None = None
    changed_helpers: list[str] = Field(default_factory=list)
    reason: str | None = None


class AstDiffResult(BaseModel):
    """Commit-aware AST diff result driving selective re-profiling (Q-11)."""

    model_config = ConfigDict(frozen=True)

    base_commit: str | None = None
    target_commit: str | None = None
    base_analyzer_version: str
    target_analyzer_version: str
    base_scorer_version: str
    target_scorer_version: str
    version_changed: bool = False
    entries: list[RouteDiffEntry] = Field(default_factory=list)
    reprofile_route_ids: list[str] = Field(default_factory=list)
    unchanged_route_ids: list[str] = Field(default_factory=list)


class NetworkEgressRule(BaseModel):
    """Explicit IP/CIDR + port allowlist entry for generated workload egress."""

    model_config = ConfigDict(frozen=True)

    cidr: str
    ports: list[int] = Field(min_length=1, max_length=32)
    protocol: Literal["TCP", "UDP"] = "TCP"

    @field_validator("cidr")
    @classmethod
    def _validate_cidr(cls, value: str) -> str:
        try:
            return str(ipaddress.ip_network(value, strict=True))
        except ValueError as exc:
            raise ValueError(f"invalid network policy CIDR: {value!r}") from exc

    @field_validator("ports")
    @classmethod
    def _validate_ports(cls, values: list[int]) -> list[int]:
        if any(isinstance(value, bool) or not 1 <= value <= 65535 for value in values):
            raise ValueError("network policy ports must be between 1 and 65535")
        if len(set(values)) != len(values):
            raise ValueError("network policy ports must be unique")
        return values


class BackingServiceInput(BaseModel):
    """Statically detected backing service passed into Stage 2."""

    model_config = ConfigDict(frozen=True)

    name: Literal["redis", "postgres", "mongodb"]
    port: int = 0
    engine: Literal["redis", "valkey", "postgres", "mongodb"] = "redis"


class CompilerConfig(BaseModel):
    """Configuration for Stage 2 artifact synthesis."""

    model_config = ConfigDict(frozen=True)

    app_name: str
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
    image_repo: str = "cloudforge/workload"
    image_tag: str = "latest"
    entrypoint: str = "app:app"
    entrypoint_factory: bool = False
    # Folder, relative to the repository, that Python imports from.
    python_path: str = Field(default=".", pattern=r"^(?:\.|\w[\w.-]*(?:/\w[\w.-]*)*)$")
    port: int = 8000
    health_path: str | None = None
    namespace: str = "default"
    secret_name: str | None = None
    replicas: int = 1
    read_only_root_fs: bool = True
    support_tier: Literal[
        "tier1_native", "tier2_universal", "tier3_phase1_only", "phase1_fallback"
    ] = "tier1_native"
    manager: str = "requirements"
    native_addons: list[str] = Field(default_factory=list)
    writable_paths: list[str] = Field(default_factory=lambda: ["/tmp"])
    relaxed_security_context: bool = False
    stateless_confirmed: bool = False
    n_max: int = Field(default=20, ge=1, le=1000)
    build_command: str | None = None
    runtime_entrypoint: str | None = None
    base_image: str | None = None
    byod_dockerfile: bool = False
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    build_strategy: Literal["native_template", "byod", "paketo"] = "native_template"
    warmup_seconds: float = Field(default=5.0, ge=0.0, le=300.0)
    # Optional explicit override for env keys that must live in a Secret even
    # when the name-pattern heuristic would call them non-secret.
    secret_keys: list[str] = Field(default_factory=list)
    network_policy_egress_allowlist: list[NetworkEgressRule] = Field(
        default_factory=list, max_length=64
    )
    backing_services: list[BackingServiceInput] = Field(default_factory=list)
    iac_enabled: bool = True
    aws_region: str = "us-east-1"
    environment: Literal["dev", "staging", "prod"] = "prod"
    hostname: str | None = None
    oidc_role_arn: str | None = None
    github_repo: str | None = None
    github_branch: str = "main"
    state_bucket: str | None = None
    state_lock_table: str | None = None
    waf_enabled: bool = True
    terraform_bin: str = "terraform"

    @field_validator("app_name")
    @classmethod
    def _validate_app_name(cls, value: str) -> str:
        return validate_dns_label(value, "app_name")

    @field_validator("runtime_entrypoint")
    @classmethod
    def _validate_runtime_entrypoint(cls, value: str | None) -> str | None:
        return None if value is None else validate_entrypoint(value, "express")

    @field_validator("namespace")
    @classmethod
    def _validate_namespace(cls, value: str) -> str:
        return validate_dns_label(value, "namespace")

    @field_validator("secret_name")
    @classmethod
    def _validate_secret_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_label(value, "secret_name")

    @field_validator("image_repo")
    @classmethod
    def _validate_image_repo(cls, value: str) -> str:
        return validate_image_repo(value)

    @field_validator("image_tag")
    @classmethod
    def _validate_image_tag(cls, value: str) -> str:
        return validate_image_tag(value)

    @field_validator("port")
    @classmethod
    def _validate_port(cls, value: int) -> int:
        return validate_port(value)

    @field_validator("replicas")
    @classmethod
    def _validate_replicas(cls, value: int) -> int:
        return validate_replicas(value)

    @field_validator("secret_keys")
    @classmethod
    def _validate_secret_keys(cls, value: list[str]) -> list[str]:
        return validate_env_keys(value)

    @model_validator(mode="after")
    def _validate_entrypoint_for_framework(self) -> CompilerConfig:
        non_module_entrypoints = {
            "spa",
            "django",
            "spring",
            "go",
            "nextjs",
            "nestjs",
            "fastify",
            "byod",
            "react",
        }
        if self.framework in non_module_entrypoints:
            return self
        validate_entrypoint(self.entrypoint, self.framework)
        return self


class CalibrationBounds(BaseModel):
    """Stage 3 calibration bounds consumed by Phase 2 artifact synthesis."""

    model_config = ConfigDict(frozen=True)

    c_max_cpu_cores: float = Field(gt=0.0)
    m_idle_bytes: int = Field(ge=0)
    m_peak_bytes: int = Field(gt=0)
    c_max_mem_bytes: int = Field(gt=0)
    theta_safety: float = Field(
        default_factory=lambda: load_defaults().autoscaling.theta_safety,
        gt=0.0,
        le=1.0,
    )
    delta_t_boot_seconds: float = Field(default=0.0, ge=0.0)
    # Provenance carried from Stage 3b into the rendered manifest annotations.
    app_name: str | None = None
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ] | None = None
    calibration_id: str | None = None
    artifact_sha256: str | None = None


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

    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
    dockerfile: str
    ci_workflow: str
    probe_path: str
    probe_warning: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    dockerignore: str = ""
    hadolint_passed: bool = False
    hadolint_warnings: list[str] = Field(default_factory=list)
    ci_workflow_valid: bool = False
    support_tier: str = "tier1_native"
    manager: str = "requirements"
    byod_validation: str | None = None
    build_strategy: Literal["native_template", "byod", "paketo"] = "native_template"
    buildpacks_plan: str | None = None
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    prior_kind: str = "ast"
    partial_discovery: bool = False
    adapter_warnings: list[str] = Field(default_factory=list)


class CompiledArtifacts(BaseModel):
    """Full Phase 2 artifact bundle owned by artifact-compiler."""

    model_config = ConfigDict(frozen=True)

    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
    dockerfile: str
    ci_workflow: str
    dockerignore: str = ""
    k8s_deployment: str
    k8s_service: str
    k8s_configmap: str = ""
    k8s_secret: str = ""
    k8s_networkpolicy: str = ""
    resources: ResourceSpec
    probe_path: str
    probe_warning: str | None = None
    env_keys: list[str] = Field(default_factory=list)
    config_keys: list[str] = Field(default_factory=list)
    secret_keys: list[str] = Field(default_factory=list)
    secret_warning: str | None = None
    network_policy_warning: str | None = None
    calibration_id: str | None = None
    calibration_sha256: str | None = None
    hadolint_passed: bool = False
    hadolint_warnings: list[str] = Field(default_factory=list)
    kubeconform_passed: bool = False
    ci_workflow_valid: bool = False
    support_tier: str = "tier1_native"
    controller_config: str = ""
    n_max: int = 20
    relaxed_security_context: bool = False
    phase1_fallback: bool = False
    startup_diagnostic: str | None = None
    backing_services: list[dict[str, object]] = Field(default_factory=list)
    build_strategy: Literal["native_template", "byod", "paketo"] = "native_template"
    buildpacks_plan: str | None = None
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    prior_kind: str = "ast"
    partial_discovery: bool = False
    adapter_warnings: list[str] = Field(default_factory=list)
    terraform_files: dict[str, str] = Field(default_factory=dict)
    helm_files: dict[str, str] = Field(default_factory=dict)
    cd_workflow: str = ""
    iac_validation: dict[str, dict[str, str]] = Field(default_factory=dict)
    iac_summary: dict[str, object] = Field(default_factory=dict)
    iac_enabled: bool = False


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
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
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
    framework: Literal[
        "fastapi",
        "flask",
        "express",
        "django",
        "spring",
        "go",
        "nextjs",
        "nestjs",
        "fastify",
        "byod",
        "react",
        "spa",
    ]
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
    used_fallback_cpu: bool = False
    used_fallback_mem: bool = False
    cpu_prior_reason: str | None = None
    mem_prior_reason: str | None = None
    ridge_lambda_cpu: float = Field(ge=0.0)
    ridge_lambda_mem: float = Field(ge=0.0)
    cpu_r2_diag: float
    mem_r2_diag: float


class CalibrationArtifact(BaseModel):
    """Versioned real Stage 3a/3b calibration consumed by Gate C."""

    model_config = ConfigDict(frozen=True)

    app_name: str
    framework: str
    kind: str  # base | s3
    calibration: CalibrationResult
    fallback: FallbackPlan
    gate_a_attempt_id: str
    source_commit: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    image_digest: str
    route_weights_source: str = "stage3b_residual_ridge"
    http_errors: int = 0
    max_throttle_ratio: float = 0.0


class AutoscalerConfig(BaseModel):
    """Frozen Day-One autoscaler parameters (DECISIONS.md §2, Q-28 Option 1)."""

    model_config = ConfigDict(frozen=True)

    alpha: float = Field(
        default_factory=lambda: load_defaults().holt.alpha, gt=0.0, lt=1.0
    )
    beta: float = Field(
        default_factory=lambda: load_defaults().holt.beta, gt=0.0, lt=1.0
    )
    tau_seconds: float = Field(
        default_factory=lambda: load_defaults().holt.tau_seconds, gt=0.0
    )
    gamma_boot: float = Field(
        default_factory=lambda: load_defaults().autoscaling.gamma_boot, gt=0.0, le=1.0
    )
    gamma_cap: float = Field(
        default_factory=lambda: load_defaults().autoscaling.gamma_cap, gt=0.0, le=1.0
    )
    theta_safety: float = Field(
        default_factory=lambda: load_defaults().autoscaling.theta_safety,
        gt=0.0,
        le=1.0,
    )
    n_min: int = Field(default_factory=lambda: load_defaults().autoscaling.n_min, ge=1)
    n_max: int = Field(default_factory=lambda: load_defaults().autoscaling.n_max, ge=1)
    scale_down_cooldown_seconds: float = Field(
        default_factory=lambda: load_defaults().autoscaling.scale_down_cooldown_seconds,
        ge=0.0,
    )
    w_cpu_uniform: float = Field(
        default_factory=lambda: load_defaults().calibration.w_cpu_uniform, gt=0.0
    )
    w_mem_uniform: float = Field(
        default_factory=lambda: load_defaults().calibration.w_mem_uniform, gt=0.0
    )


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
    p50_latency_ms: float = Field(default=0.0, ge=0.0)
    latency_sample_count: int = Field(default=0, ge=0)
    request_count: int = Field(default=0, ge=0)
    sla_violation_rate: float = Field(ge=0.0, le=1.0)
    shed_429_rate: float = Field(ge=0.0, le=1.0)
    error_5xx_rate: float = Field(ge=0.0, le=1.0)
    oom_kills: int = Field(default=0, ge=0)
    memory_peak_bytes: int = Field(default=0, ge=0)
    cpu_throttle_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    allocated_mem_byte_seconds: float = Field(ge=0.0)
    actual_mem_byte_seconds: float = Field(ge=0.0)
    mem_utilization_efficiency: float = Field(ge=0.0)
    replica_seconds: float = Field(gt=0.0)
    mape: float = Field(ge=0.0)
    ewma_convergence_error: float = Field(ge=0.0)
    ewma_convergence_cycle: int | None = None
    reprofiled_routes_count: int | None = None
    metric_source: Literal["simulated_samples", "live_k6_prometheus_cgroup"] = (
        "simulated_samples"
    )
    calibration_artifact_sha256: str | None = None
    s3_regression_tick: int | None = None


class PerCellComparison(BaseModel):
    """Paired statistics for one (baseline, metric, app, scenario) cell."""

    model_config = ConfigDict(frozen=True)

    baseline_arm: str
    metric: str
    app_name: Literal["fastapi", "express"]
    scenario: Literal["S1", "S2", "S3", "S4"]
    n_pairs: int = Field(ge=1)
    mean_delta: float
    median_delta: float
    pct_improvement: float | None = None
    ci_95_low: float
    ci_95_high: float
    raw_p_value: float = Field(ge=0.0, le=1.0)
    holm_adjusted_p_value: float = Field(ge=0.0, le=1.0)


class ParetoPoint(BaseModel):
    """Cost/performance point for the Pareto frontier."""

    model_config = ConfigDict(frozen=True)

    arm: str
    config_label: str
    app_name: Literal["fastapi", "express"]
    scenario: Literal["S1", "S2", "S3", "S4"]
    allocated_mem_byte_seconds: float = Field(ge=0.0)
    p99_latency_ms: float = Field(ge=0.0)
    dominated: bool = False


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
