"""Tier classification and structured compatibility diagnostics."""

from __future__ import annotations

from pathlib import Path

from cloudforge.compiler.hadolint_policy import hard_block_reasons
from cloudforge.onboarding.detect import (
    detect_backing_services,
    detect_candidates,
    detect_framework,
    detect_manager,
    detect_native_addons,
    detect_port_health,
    detect_runtime_entrypoint,
    detect_typescript_build,
    detect_writable_paths,
)
from cloudforge.onboarding.models import OnboardingProfile

_SUPPORTED_NATIVE = {"fastapi", "flask", "express"}
_BUILDER_REQUIRED = {"django", "spring", "go", "nextjs"}


def _diagnostic_message(code: str, framework: str) -> str:
    if code == "requires_builder_or_dockerfile":
        return (
            f"Detected a {framework} application. Sprint 11A has no native template "
            "for this stack yet. Add a Dockerfile for Phase 1 validation-only, or wait "
            "for the Sprint 11C universal builder."
        )
    if code == "phase1_only":
        return (
            "Detected a static/Phase-1 workload (assets or queue worker). CloudForge "
            "will emit hardened Phase 1 artifacts only; no sandbox calibration is claimed."
        )
    if code == "phase1_validation_only":
        return (
            "Detected an existing Dockerfile. Sprint 11A validates the Dockerfile and "
            "emits Phase 1 validation artifacts only; it does not build or execute it."
        )
    if code == "blocked_unsafe":
        return (
            "The supplied Dockerfile violates the Sprint 11A BYOD hard-block policy. "
            "No build or execution was attempted."
        )
    if code == "requires_selection":
        return "Multiple supported applications were detected; select one before starting."
    if code == "unsupported":
        return "No supported application or Dockerfile was detected."
    return "Repository is ready for the selected support tier."


def classify_repository(
    repo_path: Path, framework_hint: str | None = None
) -> OnboardingProfile:
    """Classify a repository without executing any of its code."""
    repo_path = Path(repo_path)
    candidates = detect_candidates(repo_path)
    selected: dict[str, str] | None = None
    if framework_hint:
        selected = next(
            (candidate for candidate in candidates if candidate["framework"] == framework_hint),
            None,
        )
    if selected is None and candidates:
        selected = candidates[0]

    framework = (
        selected["framework"] if selected else detect_framework(repo_path)
    )
    selected_root = repo_path / selected["path"] if selected else repo_path
    manager = detect_manager(selected_root, framework)  # type: ignore[arg-type]
    native_addons = detect_native_addons(selected_root)
    typescript_build = detect_typescript_build(selected_root)
    runtime_entrypoint = detect_runtime_entrypoint(selected_root)
    port, health_path, port_source, health_source = detect_port_health(
        selected_root, framework  # type: ignore[arg-type]
    )
    writable_paths = detect_writable_paths(selected_root, framework)  # type: ignore[arg-type]
    backing_services = detect_backing_services(selected_root, framework)  # type: ignore[arg-type]
    byod_dockerfile = (selected_root / "Dockerfile").exists()
    blocked_reasons: list[str] = []
    if byod_dockerfile:
        blocked_reasons = hard_block_reasons(
            (selected_root / "Dockerfile").read_text(encoding="utf-8", errors="ignore"),
            selected_root,
        )

    supported_candidates = [
        candidate for candidate in candidates if candidate["framework"] in _SUPPORTED_NATIVE
    ]
    needs_selection = len(supported_candidates) > 1

    if byod_dockerfile:
        support_tier = "tier2_universal"
        if blocked_reasons:
            diagnostic_code = "blocked_unsafe"
            supported = False
        else:
            diagnostic_code = "phase1_validation_only"
            supported = True
    elif framework in _SUPPORTED_NATIVE and manager != "none":
        support_tier = "tier1_native"
        diagnostic_code = "requires_selection" if needs_selection else "ready"
        supported = True
    elif framework == "react":
        support_tier = "tier3_phase1_only"
        diagnostic_code = "phase1_only"
        supported = True
    elif framework in _BUILDER_REQUIRED:
        support_tier = "tier2_universal"
        diagnostic_code = "requires_builder_or_dockerfile"
        supported = False
    else:
        support_tier = "tier2_universal"
        diagnostic_code = (
            "requires_builder_or_dockerfile"
            if framework != "unknown"
            else "unsupported"
        )
        supported = False

    return OnboardingProfile(
        supported=supported,
        framework=framework,  # type: ignore[arg-type]
        support_tier=support_tier,  # type: ignore[arg-type]
        diagnostic_code=diagnostic_code,  # type: ignore[arg-type]
        diagnostic_message=_diagnostic_message(diagnostic_code, framework),
        candidates=candidates,
        needs_selection=needs_selection,
        manager=manager,
        native_addons=native_addons,
        port=port,
        health_path=health_path,
        port_source=port_source,
        health_source=health_source,
        writable_paths=writable_paths,
        byod_dockerfile=byod_dockerfile,
        typescript_build=typescript_build,
        runtime_entrypoint=runtime_entrypoint,
        backing_services=backing_services,
        blocked_reasons=blocked_reasons,
    )


__all__ = ["classify_repository"]
