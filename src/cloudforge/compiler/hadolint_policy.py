"""Static BYOD Dockerfile policy: hard blocks vs displayed style warnings."""

from __future__ import annotations

import re
from pathlib import Path

from cloudforge.compiler.emit import ensure_build_context

_SECRET_NAME_RE = re.compile(
    r"^\s*(?:ENV|ARG)\s+[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|CREDENTIAL|API_KEY)",
    re.IGNORECASE | re.MULTILINE,
)
_SECRET_VALUE_RE = re.compile(
    r"^\s*(?:ENV|ARG)\s+\S+\s*=\s*[\"']?(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})",
    re.IGNORECASE | re.MULTILINE,
)


def hard_block_reasons(dockerfile_text: str, context_dir: Path | None = None) -> list[str]:
    """Return only the approved BYOD hard-block reasons.

    Style rules such as DL3008/DL3018 are deliberately not hard failures.
    """
    reasons: list[str] = []
    if re.search(r"^\s*#\s*syntax\s*=", dockerfile_text, re.IGNORECASE | re.MULTILINE):
        reasons.append("Dockerfile uses a # syntax= directive")
    if re.search(r"^\s*ADD\s+https?://", dockerfile_text, re.IGNORECASE | re.MULTILINE):
        reasons.append("Dockerfile uses ADD with a remote URL")
    if _SECRET_NAME_RE.search(dockerfile_text) or _SECRET_VALUE_RE.search(dockerfile_text):
        reasons.append("Dockerfile declares a secret-like ENV/ARG value")
    if context_dir is not None:
        try:
            ensure_build_context(context_dir)
        except ValueError as exc:
            reasons.append(str(exc))
    return reasons


def byod_validation_report(reasons: list[str], warnings: list[str] | None = None) -> str:
    lines = ["# BYOD Dockerfile validation", ""]
    if reasons:
        lines.append("## Hard blocks")
        lines.extend(f"- {reason}" for reason in reasons)
    else:
        lines.append("No hard-block violations found.")
    lines.extend(["", "## Style warnings"])
    if warnings:
        lines.extend(f"- {warning}" for warning in warnings)
    else:
        lines.append("No style warnings were captured in this run.")
    lines.extend(
        [
            "",
            "## Scope",
            "Sprint 11A validates only. It does not build or execute this Dockerfile.",
            "Execution remains gated behind Sprint 11B rootless BuildKit.",
        ]
    )
    return "\n".join(lines) + "\n"


__all__ = ["byod_validation_report", "hard_block_reasons"]
