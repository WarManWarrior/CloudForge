"""Trust-boundary and injection tests for Stage 2 artifact synthesis."""

from __future__ import annotations

import json

import pytest
import yaml
from pydantic import ValidationError

from cloudforge.compiler.compiler import (
    compile_phase1,
    compile_phase2,
    select_probe_path,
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
from cloudforge.sanitize import validate_env_key, validate_probe_path

_MIB = 1024 * 1024


def _route(path: str = "/health", env_keys: list[str] | None = None) -> RouteRecord:
    return RouteRecord(
        route_id=f"fastapi:GET:{path}",
        framework="fastapi",
        method="GET",
        path=path,
        handler_name="health",
        source_file="app.py",
        ast_hash="a" * 64,
        env_keys=env_keys or ["APP_ENV"],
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


def _analysis(env_keys: list[str]) -> RepositoryAnalysisResult:
    return RepositoryAnalysisResult(
        frameworks=["fastapi"],
        routes=[_route(env_keys=env_keys)],
        env_keys=env_keys,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
    )


def _bounds() -> CalibrationBounds:
    return CalibrationBounds(
        c_max_cpu_cores=1.0,
        m_idle_bytes=32 * _MIB,
        m_peak_bytes=128 * _MIB,
        c_max_mem_bytes=111 * _MIB,
    )


@pytest.mark.parametrize(
    "app_name",
    [
        'evil"\nkind: Pod',
        "UPPERCASE",
        "-leading-dash",
        "has_underscore",
        "a" * 64,
    ],
)
def test_malicious_app_name_is_rejected(app_name: str) -> None:
    with pytest.raises(ValidationError):
        CompilerConfig(app_name=app_name, framework="fastapi")


@pytest.mark.parametrize(
    "image_tag",
    ['v1"\nkind: Pod', "v1:latest", "bad tag", "", "a" * 129],
)
def test_malicious_image_tag_is_rejected(image_tag: str) -> None:
    with pytest.raises(ValidationError):
        CompilerConfig(app_name="sample-api", framework="fastapi", image_tag=image_tag)


@pytest.mark.parametrize(
    "entrypoint",
    ["app:app\"]", "app.app", "../app:app", "app:ap p", "app:app; rm -rf /", ""],
)
def test_malicious_entrypoint_is_rejected(entrypoint: str) -> None:
    with pytest.raises(ValidationError):
        CompilerConfig(
            app_name="sample-api", framework="fastapi", entrypoint=entrypoint
        )


def test_express_entrypoint_must_be_script_path() -> None:
    CompilerConfig(app_name="sample-api", framework="express", entrypoint="server.js")
    with pytest.raises(ValidationError):
        CompilerConfig(app_name="sample-api", framework="express", entrypoint="app:app")


@pytest.mark.parametrize("key", ["GOOD_KEY", "1INVALID", "BAD-KEY", "BAD\nKEY", ""])
def test_env_key_validation(key: str) -> None:
    if key == "GOOD_KEY":
        assert validate_env_key(key) == key
    else:
        with pytest.raises(ValueError):
            validate_env_key(key)


@pytest.mark.parametrize(
    "probe",
    ["/health\ninjected: true", "health", "/../etc/passwd", "/health path", '/he"alth'],
)
def test_probe_path_validation(probe: str) -> None:
    with pytest.raises(ValueError):
        validate_probe_path(probe)


def test_env_keys_are_validated_before_rendering() -> None:
    analysis = _analysis(["APP_ENV", "BAD\nKEY"])
    config = CompilerConfig(app_name="sample-api", framework="fastapi")
    with pytest.raises(ValueError, match="env key"):
        compile_phase1(analysis, config, validate=False)


def test_duplicate_env_keys_are_rejected() -> None:
    analysis = _analysis(["APP_ENV", "APP_ENV"])
    config = CompilerConfig(app_name="sample-api", framework="fastapi")
    with pytest.raises(ValueError, match="duplicate env key"):
        compile_phase1(analysis, config, validate=False)


def test_rendered_yaml_and_dockerfile_are_structurally_safe() -> None:
    analysis = _analysis(["APP_ENV", "API_TOKEN"])
    config = CompilerConfig(
        app_name="sample-api",
        framework="fastapi",
        image_repo="ghcr.io/cloudforge/sample-api",
        image_tag="v1",
        entrypoint="app:app",
        port=8000,
    )
    phase1 = compile_phase1(analysis, config, validate=False)
    ci = yaml.safe_load(phase1.ci_workflow)
    assert isinstance(ci, dict)

    cmd_lines = [
        line for line in phase1.dockerfile.splitlines() if line.startswith("CMD ")
    ]
    assert len(cmd_lines) == 1
    assert json.loads(cmd_lines[0][4:]) == [
        "uvicorn",
        "app:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
        "--workers",
        "1",
        "--no-access-log",
    ]

    compiled = compile_phase2(analysis, _bounds(), config, validate=False)
    deployment = yaml.safe_load(compiled.k8s_deployment)
    assert set(deployment) == {"apiVersion", "kind", "metadata", "spec"}
    assert deployment["metadata"]["name"] == "sample-api"
    assert "injected" not in compiled.k8s_deployment


def test_validate_false_never_calls_external_binaries(monkeypatch) -> None:
    def _boom(*args, **kwargs):
        raise AssertionError("hadolint must not run when validate=False")

    monkeypatch.setattr(
        "cloudforge.compiler.compiler.validate_dockerfile_hadolint", _boom
    )
    monkeypatch.setattr(
        "cloudforge.compiler.compiler.validate_k8s_kubeconform", _boom
    )
    analysis = _analysis(["APP_ENV"])
    config = CompilerConfig(app_name="sample-api", framework="fastapi")
    compile_phase1(analysis, config, validate=False)
    compile_phase2(analysis, _bounds(), config, validate=False)


def test_only_known_probe_paths_are_selected() -> None:
    path, warning = select_probe_path([_route("/health")])
    assert path == "/health"
    assert warning is None
