"""Pydantic request/response models for the Sprint 9 control plane."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from cloudforge.contracts.models import NetworkEgressRule
from cloudforge.sanitize import validate_port, validate_probe_path

# These reach generated Terraform and Helm files, so nothing but the plain form
# is accepted.
AwsRegion = Annotated[str, Field(pattern=r"^[a-z]{2}(?:-[a-z]+)+-[0-9]$")]
Hostname = Annotated[
    str,
    Field(
        max_length=253,
        pattern=(
            r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
            r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*$"
        ),
    ),
]
RoleArn = Annotated[
    str,
    Field(
        max_length=2048,
        pattern=r"^arn:aws(?:-[a-z]+)*:iam::[0-9]{12}:role/[A-Za-z0-9_+=,.@/-]+$",
    ),
]


class RegisterRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=12, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _require_username_or_email(self) -> RegisterRequest:
        if not (self.username or self.email):
            raise ValueError("username or email is required")
        return self


class LoginRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=254)
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _require_username_or_email(self) -> LoginRequest:
        if not (self.username or self.email):
            raise ValueError("username or email is required")
        return self


class UserOut(BaseModel):
    id: str
    username: str
    role: Literal["user", "admin"]
    email: str | None = None
    full_name: str | None = None
    is_active: bool = True


class CapabilitiesOut(BaseModel):
    research_ui: bool = False
    live_deployments_enabled: bool = False


class PasswordChange(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)


class ProjectCreate(BaseModel):
    source_kind: Literal["github", "builtin"] = "github"
    repo_url: str | None = Field(default=None, min_length=10, max_length=300)
    name: str | None = Field(default=None, max_length=100)
    github_pat: SecretStr | None = None
    builtin_app: Literal["fastapi", "express"] | None = None
    network_policy_egress_allowlist: list[NetworkEgressRule] = Field(
        default_factory=list, max_length=64
    )
    stateless_confirmed: bool = False
    relaxed_security_context: bool = False
    acknowledge_relaxed_security: bool = False
    port_override: int | None = None
    health_path_override: str | None = None
    iac_enabled: bool = True
    aws_region: AwsRegion = "us-east-1"
    environment: Literal["dev", "staging", "prod"] = "prod"
    hostname: Hostname | None = None
    oidc_role_arn: RoleArn | None = None

    @model_validator(mode="after")
    def validate_source(self) -> ProjectCreate:
        if self.source_kind == "github" and not self.repo_url:
            raise ValueError("repo_url is required for GitHub onboarding")
        if self.source_kind == "builtin" and not self.builtin_app:
            raise ValueError("builtin_app must be fastapi or express")
        if self.source_kind == "builtin" and self.github_pat is not None:
            raise ValueError("GitHub PAT is not accepted for built-in projects")
        if self.relaxed_security_context and not self.acknowledge_relaxed_security:
            raise ValueError("relaxed_security_context requires explicit acknowledgment")
        if self.port_override is not None:
            validate_port(self.port_override)
        if self.health_path_override is not None:
            validate_probe_path(self.health_path_override)
        return self


class ProjectUpdate(BaseModel):
    """Omitted fields stay as they are.

    An explicit null clears ``port_override``, ``health_path_override``,
    ``hostname`` and ``oidc_role_arn``.
    """

    service_path: str | None = Field(default=None, min_length=1, max_length=300)
    network_policy_egress_allowlist: list[NetworkEgressRule] | None = Field(
        default=None, max_length=64
    )
    stateless_confirmed: bool | None = None
    relaxed_security_context: bool | None = None
    acknowledge_relaxed_security: bool = False
    port_override: int | None = None
    health_path_override: str | None = None
    iac_enabled: bool | None = None
    aws_region: AwsRegion | None = None
    environment: Literal["dev", "staging", "prod"] | None = None
    hostname: Hostname | None = None
    oidc_role_arn: RoleArn | None = None

    @model_validator(mode="after")
    def validate_update(self) -> ProjectUpdate:
        if self.relaxed_security_context and not self.acknowledge_relaxed_security:
            raise ValueError("relaxed_security_context requires explicit acknowledgment")
        if self.port_override is not None:
            validate_port(self.port_override)
        if self.health_path_override is not None:
            validate_probe_path(self.health_path_override)
        return self


class ProjectOut(BaseModel):
    id: str
    name: str
    repo_url: str
    source_kind: Literal["github", "builtin"] = "github"
    framework: str | None
    status: str
    support_tier: str = "tier1_native"
    support_diagnostics: dict[str, Any] = Field(default_factory=dict)
    stateless_confirmed: bool = False
    relaxed_security_context: bool = False
    port_override: int | None = None
    health_path_override: str | None = None
    compatibility: dict[str, Any] = Field(default_factory=dict)
    network_policy_egress_allowlist: list[NetworkEgressRule] = Field(
        default_factory=list
    )
    iac_enabled: bool = True
    aws_region: str = "us-east-1"
    environment: str = "prod"
    hostname: str | None = None
    oidc_role_arn: str | None = None
    created_at: str
    updated_at: str


class PullRequestOut(BaseModel):
    """The last thing GitHub said about a run's pull request and its files."""

    state: Literal["none", "open", "merged", "closed", "unknown"]
    url: str | None = None
    branch: str | None = None
    expected: int = 0
    missing: list[str] = Field(default_factory=list)
    changed: list[str] = Field(default_factory=list)
    note: str | None = None
    checked_at: str


class RunOut(BaseModel):
    id: str
    project_id: str
    status: str
    stage: str
    execution_mode: str
    metric_source: str
    support_tier: str = "tier1_native"
    phase1_fallback: bool = False
    startup_diagnostic: str | None = None
    diagnostic_code: str | None = None
    error_id: str | None = None
    pull_request: PullRequestOut | None = None
    created_at: str
    updated_at: str


class ArtifactOut(BaseModel):
    id: str
    run_id: str
    name: str
    path: str = ""
    content: str
    sha256: str
    media_type: str
    created_at: str
    validator_status: dict[str, str] = Field(default_factory=dict)


class GateEvidenceOut(BaseModel):
    gate: str
    content: str
    sha256: str
    execution_mode: str
    metric_source: str
    created_at: str


class ChatSessionCreate(BaseModel):
    project_id: str


class UIContext(BaseModel):
    page: str = Field(min_length=1, max_length=300)
    project_id: str | None = Field(default=None, max_length=64)
    run_id: str | None = Field(default=None, max_length=64)


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    ui_context: UIContext | None = None


class ChatReplyOut(BaseModel):
    reply: str
    suggested_prompts: list[str]
    deep_links: list[str]
    provider: Literal["gemini", "bedrock", "fallback"]


class ChatSessionOut(BaseModel):
    id: str
    project_id: str
    provider: str
    created_at: str
    messages: list[dict[str, Any]] = Field(default_factory=list)


class SimulationRequest(BaseModel):
    scenario: Literal["S1", "S2", "S3", "S4"] = "S1"
    app: Literal["fastapi", "express"] = "fastapi"
    arm: str = "Arm-G-cloudforge-full"
    seed: int = Field(default=101, ge=0, le=2_147_483_647)
    ticks: int = Field(default=16, ge=1, le=64)


class SimulationPoint(BaseModel):
    tick: int
    rps: float
    l_cpu: float
    l_hat_cpu: float
    desired_replicas: int
    active_replicas: int
    boot_window_active: bool
    shed_429: float
    ewma_cpu: float
    throttle_ratio: float


class SimulationOut(BaseModel):
    execution_mode: Literal["calibrated_simulation"] = "calibrated_simulation"
    metric_source: Literal["simulated_samples"] = "simulated_samples"
    app: str
    scenario: str
    arm: str
    seed: int
    series: list[SimulationPoint]


class PipelineEventOut(BaseModel):
    event_id: int
    run_id: str
    stage: str
    status: str
    detail: str
    execution_mode: str
    metric_source: str
    created_at: str


class RunnerEventIn(BaseModel):
    stage: str = Field(min_length=1, max_length=64)
    status: Literal["started", "completed", "simulated", "skipped", "failed"]
    detail: str = Field(default="", max_length=500)
    execution_mode: Literal[
        "calibrated_simulation",
        "live_k3d",
        "stage3a_docker_cgroups",
        "phase1_only",
        "phase1_validation_only",
    ]
    metric_source: Literal["simulated_samples", "live_k6_prometheus_cgroup", "not_measured"]


class GateEvidenceItem(BaseModel):
    gate: str
    title: str
    content: dict[str, Any]
    sha256: str
    execution_mode: str
    metric_source: str


class RouteIntelligenceItem(BaseModel):
    route_id: str
    framework: str
    method: str
    path: str
    handler_name: str
    static_cpu_score: float
    static_mem_score: float
    w_cpu_static: float
    w_mem_static: float
    w_cpu_cal: float | None = None
    w_mem_cal: float | None = None


class CalibrationSummaryOut(BaseModel):
    available: bool = False
    source: str = "not_measured"
    artifact_sha256: str | None = None
    calibration_id: str | None = None
    c_max_cpu_cores: float | None = None
    c_max_mem_bytes: int | None = None
    m_idle_bytes: int | None = None
    m_peak_bytes: int | None = None
    delta_t_boot_seconds: float | None = None
    fallback_cpu: bool = False
    fallback_memory: bool = False
    cpu_prior_reason: str | None = None
    memory_prior_reason: str | None = None


class RouteIntelligenceOut(BaseModel):
    run_id: str
    execution_mode: str
    metric_source: str
    routes: list[RouteIntelligenceItem]
    calibration: CalibrationSummaryOut
    phase1_fallback: bool = False
    startup_diagnostic: str | None = None


class GateBSummary(BaseModel):
    passed: bool
    cluster: str
    checks: dict[str, bool]


class GateCSummary(BaseModel):
    total_runs: int
    execution_mode: str
    metric_source: str
    pareto: list[dict[str, Any]]
    per_cell: list[dict[str, Any]]


class GateSummaryOut(BaseModel):
    gate_a: dict[str, Any] | None = None
    gate_b: GateBSummary | None = None
    gate_c: GateCSummary | None = None
    evidence_hashes: dict[str, str] = Field(default_factory=dict)


class PRCreateRequest(BaseModel):
    github_pat: SecretStr
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=10000)
    include_iac: bool = True
    environment: Literal["dev", "staging", "prod"] | None = None


class PRCreateOut(BaseModel):
    pr_url: str
    pull_request: PullRequestOut


class AwsAccountCreate(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    role_arn: str = Field(pattern=r"^arn:aws:iam::\d{12}:role/[\w+=,.@-]+$")
    region: str = Field(pattern=r"^[a-z]{2}(?:-[a-z]+)+-\d$")
    external_id: str = Field(min_length=16, max_length=128)

    @model_validator(mode="after")
    def _validate_external_id(self) -> AwsAccountCreate:
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in self.external_id):
            raise ValueError("external_id contains invalid characters")
        return self


class AwsAccountOut(BaseModel):
    id: str
    label: str
    role_arn: str | None
    aws_account_id: str | None
    region: str
    status: Literal["pending", "verified", "error"]
    last_error: str | None = None
    needs_update: bool = False
    last_verified_at: str | None = None
    created_at: str
    updated_at: str


class AwsOnboardingOut(BaseModel):
    external_id: str
    region: str
    cloudforge_account_id: str | None = None
    account_id_auto_detected: bool = False
    quick_create_url: str | None = None
    template_url: str


class DeploymentCreate(BaseModel):
    aws_account_id: str = Field(min_length=1, max_length=64)
    mode: Literal["dry_run", "live"] | None = None
    cpu: int | None = Field(default=None, ge=256, le=16384)
    memory: int | None = Field(default=None, ge=512, le=122880)
    desired_count: int = Field(default=1, ge=1, le=10)
    container_port: int | None = Field(default=None, ge=1, le=65535)
    # Left out, the project's own health path is used.
    health_check_path: str | None = Field(default=None, min_length=1, max_length=200)
    env_vars: dict[str, str] = Field(default_factory=dict)
    autoscaling_enabled: bool | None = None
    min_tasks: int | None = Field(default=None, ge=1, le=10)
    max_tasks: int | None = Field(default=None, ge=1, le=10)

    @model_validator(mode="after")
    def _validate_task_bounds(self) -> DeploymentCreate:
        if (
            self.min_tasks is not None
            and self.max_tasks is not None
            and self.min_tasks > self.max_tasks
        ):
            raise ValueError("min_tasks must be less than or equal to max_tasks")
        return self

    @model_validator(mode="after")
    def _validate_paths(self) -> DeploymentCreate:
        if self.health_check_path is not None:
            validate_probe_path(self.health_check_path)
        if len(self.env_vars) > 32:
            raise ValueError("at most 32 environment variables are allowed")
        for key, value in self.env_vars.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key):
                raise ValueError(f"invalid environment variable name {key!r}")
            if key == "PORT":
                raise ValueError("PORT is managed by CloudForge")
            if len(value) > 2048:
                raise ValueError(f"environment variable {key} is too long")
            if any(ord(ch) < 0x20 and ch not in "\n\t" for ch in value):
                raise ValueError(f"environment variable {key} contains control characters")
        return self


class DeploymentOut(BaseModel):
    id: str
    project_id: str
    aws_account_id: str
    mode: Literal["dry_run", "live"]
    status: str
    region: str
    cpu: int
    memory: int
    desired_count: int
    container_port: int
    health_check_path: str
    env_vars: dict[str, str] = Field(default_factory=dict)
    autoscaling_enabled: bool = True
    min_tasks: int = 1
    max_tasks: int = 4
    plan_summary: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, str] = Field(default_factory=dict)
    logs: list[str] = Field(default_factory=list)
    error_message: str | None = None
    last_event: str = ""
    created_at: str
    updated_at: str
    started_at: str | None = None
    completed_at: str | None = None


class DeploymentScalingEventOut(BaseModel):
    id: str
    deployment_id: str
    timestamp: str
    observed_cpu_pct: float | None = None
    observed_mem_pct: float | None = None
    observed_rps: float | None = None
    forecast_load: float | None = None
    previous_tasks: int
    desired_tasks: int
    action: Literal["scale_out", "scale_in", "hold", "error"]
    reason: str = ""


class DeploymentAutoscalingOut(BaseModel):
    deployment_id: str
    enabled: bool
    min_tasks: int
    max_tasks: int
    interval_sec: int
    latest: DeploymentScalingEventOut | None = None
    events: list[DeploymentScalingEventOut] = Field(default_factory=list)


class DeploymentAutoscalingUpdate(BaseModel):
    enabled: bool | None = None
    min_tasks: int | None = Field(default=None, ge=1, le=10)
    max_tasks: int | None = Field(default=None, ge=1, le=10)


class AdminUserUpdate(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None
    disabled: bool | None = None


class ErrorOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    error_id: str
    message: str
