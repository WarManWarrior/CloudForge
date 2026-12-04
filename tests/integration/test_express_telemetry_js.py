"""Node-backed Express telemetry integration tests.

These tests spawn Node, so they live outside ``tests/unit`` and are skipped
when Node is unavailable (for example on a unit-only runner).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _node_executable() -> str:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available")
    try:
        subprocess.run([node, "--version"], check=True, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("node is not executable in this environment")
    return node


@pytest.mark.integration
@pytest.mark.node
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
        [_node_executable(), "-e", script],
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


@pytest.mark.integration
@pytest.mark.node
def test_express_leak_free_release_on_close_and_health_exemption() -> None:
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
      {{ route: {{ path: "/health", methods: {{ get: true }} }} }},
      {{ route: {{ path: "/work", methods: {{ get: true }} }} }},
    ],
  }},
}};
let inFlight = 0;
const mw = createTelemetryMiddleware({{
  app: fakeApp,
  admissionChecker: () => {{
    if (inFlight >= 1) return false;
    inFlight += 1;
    return true;
  }},
  admissionReleaser: () => {{
    inFlight -= 1;
  }},
}});

function simAbortedClose(path) {{
  const listeners = {{}};
  const req = {{ method: "GET", path }};
  const res = {{
    setHeader() {{}},
    status() {{ return this; }},
    send() {{}},
    json() {{}},
    on(ev, cb) {{ listeners[ev] = cb; }},
  }};
  mw(req, res, () => {{
    if (listeners.close) listeners.close();
    if (listeners.finish) listeners.finish();
  }});
}}

simAbortedClose("/health");
const afterHealth = inFlight;
simAbortedClose("/work");
const afterWork = inFlight;
console.log(JSON.stringify({{ afterHealth, afterWork }}));
"""
    proc = subprocess.run(
        [_node_executable(), "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["afterHealth"] == 0
    assert data["afterWork"] == 0
