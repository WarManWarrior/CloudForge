"""Shared-token authentication for /internal/admission and /internal/status."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from cloudforge.auth import ADMISSION_TOKEN_ENV, verify_shared_token
from cloudforge.controller.loop import Controller, ControllerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_PATH = REPO_ROOT / "benchmarks" / "fastapi_app" / "app.py"


def _load_benchmark_app():
    spec = importlib.util.spec_from_file_location("cloudforge_gateb_benchmark_app", APP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_verify_shared_token_fails_closed() -> None:
    assert verify_shared_token("secret", "secret") is True
    assert verify_shared_token("secret", "wrong") is False
    assert verify_shared_token("", "") is False
    assert verify_shared_token(None, "secret") is False
    assert verify_shared_token("secret", None) is False


def test_internal_endpoints_require_matching_token(monkeypatch) -> None:
    monkeypatch.setenv(ADMISSION_TOKEN_ENV, "unit-test-token")
    module = _load_benchmark_app()
    client = TestClient(module.app)

    payload = {
        "active_replicas": 1,
        "c_max_cpu_cores": 1.0,
        "cpu_seconds_per_request": 0.01,
        "service_time_seconds": 0.04,
        "boot_window_active": True,
    }

    assert client.get("/internal/status").status_code == 401
    assert (
        client.get(
            "/internal/status", headers={"x-cloudforge-token": "wrong"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/internal/status", headers={"x-cloudforge-token": "unit-test-token"}
        ).status_code
        == 200
    )
    assert client.post("/internal/admission", json=payload).status_code == 401
    assert (
        client.post(
            "/internal/admission",
            json=payload,
            headers={"x-cloudforge-token": "unit-test-token"},
        ).status_code
        == 200
    )


def test_internal_endpoints_fail_closed_when_token_unset(monkeypatch) -> None:
    monkeypatch.delenv(ADMISSION_TOKEN_ENV, raising=False)
    module = _load_benchmark_app()
    client = TestClient(module.app)
    assert client.get("/internal/status").status_code == 401


def test_controller_sends_admission_token(monkeypatch) -> None:
    captured: dict[str, str] = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=0):
        captured.update(dict(request.header_items()))
        return _Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    class _Apps:
        def read_namespaced_deployment(self, name, namespace):
            return SimpleNamespace(spec=SimpleNamespace(replicas=1))

    config = ControllerConfig(
        namespace="cloudforge-gateb",
        deployment="gateb-fastapi",
        label_selector="app=gateb-fastapi",
        admission_token="controller-token",
    )
    controller = Controller(config, core_api=object(), apps_api=_Apps())
    controller._post_admission("10.0.0.1", boot_window_active=True)
    header_names = {name.lower(): value for name, value in captured.items()}
    assert header_names["x-cloudforge-token"] == "controller-token"
