"""IaC bundle contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class ValidationResult:
    status: Literal["passed", "failed", "skipped", "unavailable"]
    output: str = ""
    tool_version: str | None = None

    def as_dict(self) -> dict[str, str]:
        payload = {"status": self.status, "output": self.output[:4000]}
        if self.tool_version:
            payload["tool_version"] = self.tool_version
        return payload


@dataclass(frozen=True)
class IaCBundle:
    terraform_files: dict[str, str] = field(default_factory=dict)
    helm_files: dict[str, str] = field(default_factory=dict)
    cd_workflow: str = ""
    validation: dict[str, ValidationResult] = field(default_factory=dict)
    summary: dict[str, object] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


__all__ = ["IaCBundle", "ValidationResult"]
