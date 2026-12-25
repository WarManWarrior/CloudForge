"""Tiered onboarding contracts shared by the API, compiler, and corpus harness."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SupportTier = Literal[
    "tier1_native",
    "tier2_universal",
    "tier3_phase1_only",
    "phase1_fallback",
]

DiagnosticCode = Literal[
    "ready",
    "requires_selection",
    "requires_builder_or_dockerfile",
    "phase1_only",
    "phase1_validation_only",
    "byod_buildable",
    "blocked_unsafe",
    "unsupported",
    "clone_failed",
]

Framework = Literal[
    "fastapi",
    "flask",
    "express",
    "nestjs",
    "fastify",
    "django",
    "spring",
    "go",
    "nextjs",
    "react",
    "byod",
    "unknown",
]

Manager = Literal[
    "requirements",
    "uv",
    "poetry",
    "pyproject",
    "npm",
    "pnpm",
    "yarn",
    "maven",
    "gradle",
    "go_modules",
    "none",
]


class BackingService(BaseModel):
    """A statically detected external service requirement."""

    model_config = ConfigDict(frozen=True)

    name: Literal["redis", "postgres", "mongodb"]
    port: int
    evidence: list[str] = Field(default_factory=list)
    driver: str | None = None


class OnboardingProfile(BaseModel):
    """Deterministic, static classification of one repository."""

    model_config = ConfigDict(frozen=True)

    supported: bool
    framework: Framework = "unknown"
    support_tier: SupportTier = "tier2_universal"
    diagnostic_code: DiagnosticCode = "requires_builder_or_dockerfile"
    diagnostic_message: str = ""
    candidates: list[dict[str, str]] = Field(default_factory=list)
    needs_selection: bool = False
    manager: Manager = "none"
    native_addons: list[str] = Field(default_factory=list)
    port: int | None = None
    health_path: str | None = None
    port_source: str | None = None
    health_source: str | None = None
    writable_paths: list[str] = Field(default_factory=lambda: ["/tmp"])
    stateless_confirmed: bool = False
    relaxed_security_context: bool = False
    byod_dockerfile: bool = False
    typescript_build: bool = False
    runtime_entrypoint: str | None = None
    app_entrypoint: str | None = None
    entrypoint_factory: bool = False
    python_path: str = "."
    startup_warnings: list[str] = Field(default_factory=list)
    backing_services: list[BackingService] = Field(default_factory=list)
    blocked_reasons: list[str] = Field(default_factory=list)
    adapter_id: str = "legacy"
    adapter_version: str = "0"
    build_strategy: str = "native_template"
    prior_kind: str = "ast"
    discovery_source: str = "ast_full"
    warmup_seconds: float = 5.0
    requires_relaxed_security_ack: bool = False
    runtime_version: str | None = None

    def to_compatibility(self) -> dict[str, Any]:
        """Return the legacy detect_repository keys plus tier/diagnostic data."""
        return {
            "supported": self.supported,
            "framework": None if self.framework in {"unknown", "byod"} else self.framework,
            "candidates": self.candidates,
            "needs_selection": self.needs_selection,
            "reason": (
                None
                if self.diagnostic_code == "ready"
                else self.diagnostic_message or None
            ),
            "support_tier": self.support_tier,
            "diagnostic_code": self.diagnostic_code,
            "diagnostic_message": self.diagnostic_message,
            "manager": self.manager,
            "native_addons": self.native_addons,
            "port": self.port,
            "health_path": self.health_path,
            "port_source": self.port_source,
            "health_source": self.health_source,
            "writable_paths": self.writable_paths,
            "stateless_confirmed": self.stateless_confirmed,
            "relaxed_security_context": self.relaxed_security_context,
            "byod_dockerfile": self.byod_dockerfile,
            "typescript_build": self.typescript_build,
            "runtime_entrypoint": self.runtime_entrypoint,
            "app_entrypoint": self.app_entrypoint,
            "entrypoint_factory": self.entrypoint_factory,
            "python_path": self.python_path,
            "startup_warnings": self.startup_warnings,
            "backing_services": [service.model_dump() for service in self.backing_services],
            "blocked_reasons": self.blocked_reasons,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "build_strategy": self.build_strategy,
            "prior_kind": self.prior_kind,
            "discovery_source": self.discovery_source,
            "warmup_seconds": self.warmup_seconds,
            "requires_relaxed_security_ack": self.requires_relaxed_security_ack,
            "runtime_version": self.runtime_version,
        }
