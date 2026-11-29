"""Unit tests for FastAPI ASGI, Flask WSGI, and Express.js telemetry middleware."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from flask import Flask

from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.collector import TelemetryCollector
from cloudforge.telemetry.wsgi import install_flask_telemetry

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_express_js_middleware_normalizes_paths_excludes_metrics_and_sheds_429() -> None:
    js_path = (
        REPO_ROOT
        / "src"
        / "cloudforge"
        / "telemetry"
        / "express"
        / "cloudforge_telemetry.js"
    )
    script = f"""
const {{ createTelemetryMiddleware }} = require({json.dumps(str(js_path))});
const fakeApp = {{
  _router: {{
    stack: [
      {{ route: {{ path: "/orders/:id", methods: {{ get: true }} }} }},
    ],
  }},
}};
let shed = false;
let handlerCalls = 0;
const mw = createTelemetryMiddleware({{
  app: fakeApp,
  admissionChecker: () => !shed,
  windowSeconds: 5,
}});

function invoke(method, path) {{
  let status = 200;
  let headers = {{}};
  let body = null;
  let finishCb = null;
  const req = {{ method, path }};
  const res = {{
    setHeader(k, v) {{ headers[k] = v; }},
    status(s) {{ status = s; return this; }},
    send(b) {{ body = b; }},
    json(b) {{ body = b; }},
    on(ev, cb) {{ if (ev === "finish") finishCb = cb; }},
  }};
  mw(req, res, () => {{
    handlerCalls += 1;
    req.route = {{ path: "/orders/:id" }};
    if (finishCb) finishCb();
  }});
  return {{ status, headers, body }};
}}

const r1 = invoke("GET", "/orders/101");
const r2 = invoke("GET", "/orders/202");
shed = true;
const r429 = invoke("GET", "/orders/303");
const rMetrics = invoke("GET", "/metrics");
const win = mw.snapshotWindow();
console.log(JSON.stringify({{ r1, r2, r429, rMetrics, handlerCalls, win }}));
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["handlerCalls"] == 2
    assert data["r429"]["status"] == 429
    assert data["r429"]["headers"]["Retry-After"] == "5"
    assert 'route="/orders/:id"' in data["rMetrics"]["body"]
    assert "/metrics" not in data["rMetrics"]["body"]
    assert data["win"]["route_rates_rps"]["express:GET:/orders/:id"] == 2 / 5.0
