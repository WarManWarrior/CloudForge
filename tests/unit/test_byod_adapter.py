"""BYOD adapter: hard blocks, opt-in relaxed context, and style warnings."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.compiler.hadolint_policy import style_warning_status, style_warnings
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "11_byod_root_only"


def _bounds(config: CompilerConfig) -> CalibrationBounds:
    mib = 1024 * 1024
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * mib,
        m_peak_bytes=128 * mib,
        c_max_mem_bytes=111 * mib,
        delta_t_boot_seconds=5.0,
        app_name=config.app_name,
        framework=config.framework,
    )


def _config(*, relaxed: bool) -> CompilerConfig:
    return CompilerConfig(
        app_name="byod-test",
        framework="byod",
        port=8000,
        health_path="/health",
        support_tier="tier2_universal",
        writable_paths=["/tmp", "/var/cache/app"],
        relaxed_security_context=relaxed,
        adapter_id="byod",
        adapter_version="1.0.0",
        build_strategy="byod",
    )


def _compiled(relaxed: bool):
    config = _config(relaxed=relaxed)
    analysis = analyze_repository_full(
        FIXTURE, framework_hint="byod", health_path="/health"
    )
    phase1 = compile_phase1(analysis, config, repo_path=FIXTURE)
    compiled = compile_phase2(
        analysis,
        _bounds(config),
        config,
        validate=False,
        phase1=phase1,
        repo_path=FIXTURE,
    )
    return phase1, compiled


def test_byod_uses_the_user_dockerfile_without_mutation() -> None:
    original = (FIXTURE / "Dockerfile").read_text(encoding="utf-8")
    phase1, _ = _compiled(relaxed=False)
    assert phase1.dockerfile == original
    assert "USER root" in phase1.dockerfile
    assert phase1.byod_validation is not None
    assert "hard blocks before any build" in phase1.byod_validation
    assert (FIXTURE / "Dockerfile").read_text(encoding="utf-8") == original


def test_relaxed_security_context_is_not_enabled_silently() -> None:
    _, hardened = _compiled(relaxed=False)
    assert 'cloudforge.io/security-context: "hardened"' in hardened.k8s_deployment
    assert "runAsNonRoot: true" in hardened.k8s_deployment
    assert "runAsUser: 0" not in hardened.k8s_deployment


def test_acknowledged_relaxed_context_adds_empty_dir_and_badge() -> None:
    _, relaxed = _compiled(relaxed=True)
    assert 'cloudforge.io/security-context: "relaxed"' in relaxed.k8s_deployment
    assert "runAsNonRoot: false" in relaxed.k8s_deployment
    assert "readOnlyRootFilesystem: false" in relaxed.k8s_deployment
    assert "emptyDir: {}" in relaxed.k8s_deployment
    assert "mountPath: \"/var/cache/app\"" in relaxed.k8s_deployment
    assert "runAsUser: 0" not in relaxed.k8s_deployment


def test_style_warnings_degrade_cleanly_without_hadolint(monkeypatch) -> None:
    monkeypatch.setattr(
        "cloudforge.compiler.hadolint_policy.shutil.which", lambda _: None
    )
    assert style_warnings("FROM alpine:3.20\n") == []
    assert style_warning_status("FROM alpine:3.20\n") == "unavailable"


def test_style_warnings_parse_hadolint_json(monkeypatch) -> None:
    class _Proc:
        returncode = 1
        stdout = '[{"code": "DL3008", "line": 2, "message": "pin versions"}]'
        stderr = ""

    monkeypatch.setattr(
        "cloudforge.compiler.hadolint_policy.shutil.which", lambda _: "/bin/hadolint"
    )
    monkeypatch.setattr(
        "cloudforge.compiler.hadolint_policy.subprocess.run", lambda *a, **k: _Proc()
    )
    warnings = style_warnings("FROM alpine:3.20\nRUN apt-get install curl\n")
    assert warnings and "DL3008" in warnings[0]
    assert style_warning_status("FROM alpine:3.20\n") == "warned"
