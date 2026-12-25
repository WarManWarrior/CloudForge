"""Manifest hardening: startup probes, ConfigMap/Secret split, provenance."""

from __future__ import annotations

import pytest
import yaml

from cloudforge.compiler.compiler import compile_phase2
from cloudforge.compiler.emit import (
    dockerignore_covers,
    ensure_build_context,
    parse_dockerignore,
    write_phase1_context,
)
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    CalibrationBounds,
    CompilerConfig,
    FeatureTrace,
    RepositoryAnalysisResult,
    RouteRecord,
)
from cloudforge.sanitize import classify_env_keys

_MIB = 1024 * 1024


def _analysis(env_keys: list[str]) -> RepositoryAnalysisResult:
    route = RouteRecord(
        route_id="fastapi:GET:/health",
        framework="fastapi",
        method="GET",
        path="/health",
        handler_name="health",
        source_file="app.py",
        ast_hash="a" * 64,
        env_keys=env_keys,
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=0.0005,
        w_mem_static=1024.0,
        feature_trace=FeatureTrace(
            loop_depth_weights=0.0,
            crypto_calls=0,
            sync_serialization_calls=0,
            collection_allocations=0,
            file_buffer_reads=0,
            orm_materializations=0,
            call_graph_depth=0,
        ),
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )
    return RepositoryAnalysisResult(
        frameworks=["fastapi"],
        routes=[route],
        env_keys=env_keys,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )


def _bounds(**overrides) -> CalibrationBounds:
    values = {
        "c_max_cpu_cores": 1.0,
        "m_idle_bytes": 32 * _MIB,
        "m_peak_bytes": 128 * _MIB,
        "c_max_mem_bytes": 111 * _MIB,
        "delta_t_boot_seconds": 45.0,
        "app_name": "sample-api",
        "framework": "fastapi",
        "calibration_id": "attempt-2026",
        "artifact_sha256": "a" * 64,
    }
    values.update(overrides)
    return CalibrationBounds(**values)


def _config(**overrides) -> CompilerConfig:
    values = {
        "app_name": "sample-api",
        "framework": "fastapi",
        "entrypoint": "app:app",
        "port": 8000,
    }
    values.update(overrides)
    return CompilerConfig(**values)


def test_startup_probe_covers_slow_boot_and_is_before_liveness() -> None:
    compiled = compile_phase2(
        _analysis(["APP_ENV"]), _bounds(), _config(), validate=False
    )
    deployment = yaml.safe_load(compiled.k8s_deployment)
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    startup = container["startupProbe"]
    assert startup["periodSeconds"] == 5
    assert startup["failureThreshold"] == 9
    assert startup["httpGet"]["path"] == "/health"
    assert "readinessProbe" in container
    assert "livenessProbe" in container


def test_automount_service_account_token_is_disabled() -> None:
    compiled = compile_phase2(
        _analysis(["APP_ENV"]), _bounds(), _config(), validate=False
    )
    deployment = yaml.safe_load(compiled.k8s_deployment)
    pod_spec = deployment["spec"]["template"]["spec"]
    assert pod_spec["automountServiceAccountToken"] is False


def test_configmap_and_secret_split_and_env_refs() -> None:
    compiled = compile_phase2(
        _analysis(["APP_ENV", "API_TOKEN", "DB_PASSWORD"]),
        _bounds(),
        _config(),
        validate=False,
    )
    deployment = yaml.safe_load(compiled.k8s_deployment)
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    env = {entry["name"]: entry for entry in container["env"]}

    assert set(compiled.config_keys) == {"APP_ENV"}
    assert set(compiled.secret_keys) == {"API_TOKEN", "DB_PASSWORD"}
    assert "configMapKeyRef" in env["APP_ENV"]["valueFrom"]
    assert "secretKeyRef" in env["API_TOKEN"]["valueFrom"]
    assert "secretKeyRef" in env["DB_PASSWORD"]["valueFrom"]

    configmap = yaml.safe_load(compiled.k8s_configmap)
    secret = yaml.safe_load(compiled.k8s_secret)
    assert configmap["kind"] == "ConfigMap"
    # Blank values would override the defaults written in the app, so the keys
    # are only listed as comments and the references are optional.
    assert configmap["data"] == {}
    assert '#   APP_ENV: "value"' in compiled.k8s_configmap
    assert env["APP_ENV"]["valueFrom"]["configMapKeyRef"]["optional"] is True
    assert env["API_TOKEN"]["valueFrom"]["secretKeyRef"]["optional"] is True
    assert secret["kind"] == "Secret"
    assert secret["type"] == "Opaque"
    assert secret["stringData"] == {}
    assert "#   API_TOKEN" in compiled.k8s_secret
    assert compiled.secret_warning is not None
    assert "API_TOKEN" in compiled.secret_warning


def test_explicit_secret_keys_override_heuristic() -> None:
    compiled = compile_phase2(
        _analysis(["APP_ENV", "PLAIN_SETTING"]),
        _bounds(),
        _config(secret_keys=["APP_ENV"]),
        validate=False,
    )
    assert compiled.secret_keys == ["APP_ENV"]
    assert compiled.config_keys == ["PLAIN_SETTING"]


def test_calibration_provenance_is_recorded_in_annotations() -> None:
    compiled = compile_phase2(
        _analysis(["APP_ENV"]), _bounds(), _config(), validate=False
    )
    deployment = yaml.safe_load(compiled.k8s_deployment)
    annotations = deployment["metadata"]["annotations"]
    assert annotations["cloudforge.io/calibration-id"] == "attempt-2026"
    assert annotations["cloudforge.io/calibration-sha256"] == "a" * 64


def test_mismatched_calibration_app_or_framework_is_rejected() -> None:
    with pytest.raises(ValueError, match="app_name"):
        compile_phase2(
            _analysis(["APP_ENV"]),
            _bounds(app_name="other-app"),
            _config(),
            validate=False,
        )
    with pytest.raises(ValueError, match="framework"):
        compile_phase2(
            _analysis(["APP_ENV"]),
            _bounds(framework="express"),
            _config(),
            validate=False,
        )


def test_env_classification_heuristic() -> None:
    config_keys, secret_keys = classify_env_keys(
        ["APP_ENV", "DB_PASSWORD", "API_TOKEN", "PRIVATE_KEY", "LOG_LEVEL"]
    )
    assert config_keys == ["APP_ENV", "LOG_LEVEL"]
    assert secret_keys == ["DB_PASSWORD", "API_TOKEN", "PRIVATE_KEY"]


def test_dockerignore_guard_fails_closed(tmp_path) -> None:
    context = tmp_path / "context"
    context.mkdir()
    (context / ".env").write_text("SECRET=1", encoding="utf-8")
    (context / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing .dockerignore"):
        ensure_build_context(context)

    (context / ".dockerignore").write_text(".env\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing coverage"):
        ensure_build_context(context)

    patterns = parse_dockerignore(".env\n.env.*\n.envrc\n.git\n")
    assert dockerignore_covers(patterns)
    (context / ".dockerignore").write_text(".env\n.env.*\n.envrc\n.git\n", encoding="utf-8")
    assert ensure_build_context(context) == patterns


def test_phase1_context_is_written_with_safe_dockerignore(tmp_path) -> None:
    from cloudforge.compiler.compiler import compile_phase1

    phase1 = compile_phase1(_analysis(["APP_ENV"]), _config(), validate=False)
    written = write_phase1_context(tmp_path / "ctx", phase1)
    names = {path.name for path in written}
    assert names == {"Dockerfile", ".dockerignore"}
    assert ".env" in (tmp_path / "ctx" / ".dockerignore").read_text(encoding="utf-8")
