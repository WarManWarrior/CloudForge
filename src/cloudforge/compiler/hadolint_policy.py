"""Static BYOD Dockerfile policy: hard blocks vs displayed style warnings."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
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


def style_warnings(dockerfile_text: str, *, timeout: int = 30) -> list[str]:
    """Return Hadolint style findings when the binary is available.

    The four hard blocks remain pure Python and are always enforced. When
    ``hadolint`` is absent (unit tests, wheel smoke), this returns an empty list
    and :func:`style_warning_status` reports ``"unavailable"``.
    """
    binary = shutil.which("hadolint")
    if binary is None:
        return []
    try:
        proc = subprocess.run(
            [binary, "--format", "json", "-"],
            input=dockerfile_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    try:
        findings = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return []
    warnings: list[str] = []
    if isinstance(findings, list):
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            code = str(finding.get("code", "DL0000"))
            message = str(finding.get("message", "style finding"))
            line = finding.get("line")
            warnings.append(f"{code} line {line}: {message}" if line else f"{code}: {message}")
    return sorted(set(warnings))


def style_warning_status(dockerfile_text: str) -> str:
    if shutil.which("hadolint") is None:
        return "unavailable"
    return "warned" if style_warnings(dockerfile_text) else "passed"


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
            "CloudForge enforces the hard blocks before any build. Standard style "
            "findings are advisory; the user Dockerfile is never rewritten.",
            "BYOD builds execute inside the hardened rootless sandbox when real mode is enabled.",
        ]
    )
    return "\n".join(lines) + "\n"


__all__ = ["byod_validation_report", "hard_block_reasons", "style_warning_status", "style_warnings"]
