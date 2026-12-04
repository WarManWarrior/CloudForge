"""Unit tests for FastAPI ASGI and Flask WSGI telemetry middleware."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from flask import Flask

from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.collector import TelemetryCollector
from cloudforge.telemetry.wsgi import install_flask_telemetry


def test_fastapi_asgi_middleware_normalizes_paths_excludes_metrics_and_sheds_429() -> None:
    handler_calls = 0
    app = FastAPI()

    @app.get("/users/{user_id}")
    def get_user(user_id: int) -> dict[str, int]:
        nonlocal handler_calls
        handler_calls += 1
        return {"user_id": user_id}

    shed_next = False
    collector = TelemetryCollector(tau_seconds=5.0)
    wrapped = CloudForgeASGIMiddleware(
        app,
        collector=collector,
        admission_checker=lambda _rid: not shed_next,
    )
    client = TestClient(wrapped)

    assert client.get("/users/42").status_code == 200
    assert client.get("/users/99").status_code == 200
    assert handler_calls == 2

    # Pre-dispatch admission shedding blocks before handler runs
    shed_next = True
    r_429 = client.get("/users/100")
    assert r_429.status_code == 429
    assert r_429.headers["retry-after"] == "5"
    assert handler_calls == 2

    # /metrics is excluded from route counting
    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert 'route="/users/{user_id}"' in metrics_resp.text
    assert "/metrics" not in metrics_resp.text

    win = collector.snapshot_window(elapsed_seconds=5.0)
    assert win.route_rates_rps["fastapi:GET:/users/{user_id}"] == 2 / 5.0
    assert win.unknown_route_rps == 0.0


def test_flask_wsgi_middleware_normalizes_paths_excludes_metrics_and_sheds_429() -> None:
    handler_calls = 0
    app = Flask(__name__)

    @app.route("/items/<int:item_id>", methods=["GET"])
    def get_item(item_id: int) -> dict[str, int]:
        nonlocal handler_calls
        handler_calls += 1
        return {"item_id": item_id}

    shed_next = False
    collector = install_flask_telemetry(
        app,
        collector=TelemetryCollector(tau_seconds=5.0),
        admission_checker=lambda _rid: not shed_next,
    )
    client = app.test_client()

    assert client.get("/items/1").status_code == 200
    assert client.get("/items/2").status_code == 200
    assert handler_calls == 2

    shed_next = True
    r_429 = client.get("/items/3")
    assert r_429.status_code == 429
    assert r_429.headers["Retry-After"] == "5"
    assert handler_calls == 2

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert 'route="/items/<int:item_id>"' in metrics_resp.text
    assert "/metrics" not in metrics_resp.text

    win = collector.snapshot_window(elapsed_seconds=5.0)
    assert win.route_rates_rps["flask:GET:/items/<int:item_id>"] == 2 / 5.0
