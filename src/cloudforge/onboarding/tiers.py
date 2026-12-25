"""Tier classification and structured compatibility diagnostics."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters import get_adapter
from cloudforge.app_startup import PythonStart, find_missing_imports, find_python_start
from cloudforge.compiler.hadolint_policy import hard_block_reasons
from cloudforge.onboarding.detect import (
    detect_backing_services,
    detect_byod_relaxed_required,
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

_NATIVE_FRAMEWORKS = {"fastapi", "flask", "express"}
_ADAPTER_FRAMEWORKS = {"django", "spring", "go", "nextjs", "nestjs", "fastify"}


def _diagnostic_message(code: str, framework: str) -> str:
    if code == "requires_builder_or_dockerfile":
        return (
            f"Detected a {framework} application. No adapter or Dockerfile is available "
            "yet; add a Dockerfile or wait for a supported auto-builder."
        )
    if code == "phase1_only":
        return (
            "Detected a static/Phase-1 workload (assets or queue worker). CloudForge "
            "will emit hardened Phase 1 artifacts only; no sandbox calibration is claimed."
        )
    if code == "phase1_validation_only":
        return (
            "Detected an existing Dockerfile. CloudForge validates the Dockerfile and "
            "emits Phase 1 validation artifacts only; it does not build or execute it."
        )
    if code == "byod_buildable":
        return (
            "Detected an existing Dockerfile that passes the hard-block policy. "
            "CloudForge can build it inside the hardened sandbox."
        )
    if code == "blocked_unsafe":
        return (
            "The supplied Dockerfile violates the BYOD hard-block policy. "
            "No build or execution was attempted."
        )
    if code == "requires_selection":
        return "Multiple supported applications were detected; select one before starting."
    if code == "unsupported":
        return "No supported application or Dockerfile was detected."
    return "Repository is ready for the selected support tier."


def _startup_warnings(
    root: Path,
    framework: str,
    python_start: PythonStart | None,
    runtime_entrypoint: str | None,
    health_source: str,
) -> list[str]:
    """Reasons the app may not start, found without running it."""

    warnings: list[str] = []
    if framework in {"fastapi", "flask"}:
        if python_start is None:
            name = "FastAPI()" if framework == "fastapi" else "Flask()"
            warnings.append(
                f"No {name} app object was found, so CloudForge will try 'app:app'."
            )
        else:
            warnings.extend(find_missing_imports(root, python_start))
    elif framework in {"express", "fastify"} and runtime_entrypoint is None:
        warnings.append(
            "No start script or server file was found, so CloudForge will try 'app.js'."
        )
    if framework in {"fastapi", "flask", "express"} and health_source == "framework_default":
        warnings.append(
            "No health route was found. Add one such as /health, or set the health path in "
            "the project settings, or the load balancer will treat the app as unhealthy."
        )
    return warnings


def classify_repository(
    repo_path: Path,
    framework_hint: str | None = None,
    *,
    service_path: str | None = None,
) -> OnboardingProfile:
    """Classify a repository without executing any of its code.

    ``service_path`` names one detected candidate by its relative path. It
    settles a multi-service repository, so ``needs_selection`` is then false.
    """
    repo_path = Path(repo_path)
    candidates = detect_candidates(repo_path)
    selected: dict[str, str] | None = None
    if service_path is not None:
        selected = next(
            (candidate for candidate in candidates if candidate["path"] == service_path),
            None,
        )
        if selected is None:
            raise ValueError("service_path is not one of the detected services")
        service_root = (repo_path / service_path).resolve()
        if not service_root.is_relative_to(repo_path.resolve()):
            raise ValueError("service_path leaves the repository")
    elif framework_hint:
        selected = next(
            (candidate for candidate in candidates if candidate["framework"] == framework_hint),
            None,
        )
    if selected is None and candidates:
        selected = candidates[0]

    framework = selected["framework"] if selected else detect_framework(repo_path)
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
            (selected_root / "Dockerfile").read_text(encoding="utf-8-sig", errors="ignore"),
            selected_root,
        )

    adapter = get_adapter(framework)
    supported_candidates = [
        candidate
        for candidate in candidates
        if candidate["framework"] in _NATIVE_FRAMEWORKS
        or candidate["framework"] in _ADAPTER_FRAMEWORKS
    ]
    needs_selection = service_path is None and len(supported_candidates) > 1

    if byod_dockerfile:
        support_tier = "tier2_universal"
        if blocked_reasons:
            diagnostic_code = "blocked_unsafe"
            supported = False
        else:
            diagnostic_code = "byod_buildable"
            supported = True
        adapter = get_adapter("byod")
    elif framework in _NATIVE_FRAMEWORKS and manager != "none":
        support_tier = "tier1_native"
        diagnostic_code = "requires_selection" if needs_selection else "ready"
        supported = True
    elif framework in _ADAPTER_FRAMEWORKS and adapter is not None:
        support_tier = "tier2_universal"
        diagnostic_code = "requires_selection" if needs_selection else "ready"
        supported = True
    elif framework == "react":
        support_tier = "tier3_phase1_only"
        diagnostic_code = "phase1_only"
        supported = True
    else:
        support_tier = "tier2_universal"
        diagnostic_code = (
            "requires_builder_or_dockerfile" if framework != "unknown" else "unsupported"
        )
        supported = False

    adapter_id = adapter.adapter_id if adapter is not None else "legacy"
    adapter_version = adapter.adapter_version if adapter is not None else "0"
    build_strategy = adapter.build.strategy if adapter is not None else "native_template"
    discovery_source = (
        adapter.route_discovery.source if adapter is not None else "ast_full"
    )
    warmup_seconds = adapter.warmup.seconds if adapter is not None else 5.0
    prior_kind = (
        "uniform_prior"
        if adapter is not None and adapter.route_discovery.partial
        else "ast"
    )
    python_start = find_python_start(selected_root, framework)
    startup_warnings: list[str] = []
    if not byod_dockerfile and supported:
        startup_warnings = _startup_warnings(
            selected_root, framework, python_start, runtime_entrypoint, health_source
        )
    runtime_version: str | None = None
    if framework == "go":
        from cloudforge.adapters.go_http import go_version

        runtime_version = go_version(selected_root)
    elif framework == "spring":
        from cloudforge.adapters.spring_boot import spring_java_version

        runtime_version = spring_java_version(selected_root)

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
        app_entrypoint=python_start.entrypoint if python_start else None,
        entrypoint_factory=python_start.factory if python_start else False,
        python_path=python_start.python_path if python_start else ".",
        startup_warnings=startup_warnings,
        backing_services=backing_services,
        blocked_reasons=blocked_reasons,
        adapter_id=adapter_id,
        adapter_version=adapter_version,
        build_strategy=build_strategy,
        prior_kind=prior_kind,
        discovery_source=discovery_source,
        warmup_seconds=warmup_seconds,
        requires_relaxed_security_ack=byod_dockerfile
        and detect_byod_relaxed_required(selected_root),
        runtime_version=runtime_version,
    )


__all__ = ["classify_repository"]
