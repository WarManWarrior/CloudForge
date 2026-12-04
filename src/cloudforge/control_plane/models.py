"""Pydantic request/response models for the Sprint 9 control plane."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    username: str
    role: Literal["user", "admin"]


class ProjectCreate(BaseModel):
    repo_url: str = Field(min_length=10, max_length=300)
    name: str | None = Field(default=None, max_length=100)
    github_pat: SecretStr | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    repo_url: str
    framework: str | None
    status: str
    compatibility: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class RunOut(BaseModel):
    id: str
    project_id: str
    status: str
    stage: str
    execution_mode: str
    metric_source: str
    error_id: str | None = None
    created_at: str
    updated_at: str


class ArtifactOut(BaseModel):
    id: str
    run_id: str
    name: str
    content: str
    sha256: str
    media_type: str
    created_at: str


class GateEvidenceOut(BaseModel):
    gate: str
    content: str
    sha256: str
    execution_mode: str
    metric_source: str
    created_at: str


class ChatSessionCreate(BaseModel):
    project_id: str


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20000)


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


class PRCreateRequest(BaseModel):
    github_pat: SecretStr
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=10000)


class PRCreateOut(BaseModel):
    pr_url: str


class AdminUserUpdate(BaseModel):
    role: Literal["user", "admin"] | None = None
    disabled: bool | None = None


class ErrorOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    error_id: str
    message: str
