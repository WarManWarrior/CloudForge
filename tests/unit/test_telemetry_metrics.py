"""Unit tests for telemetry gauges, shed counter, and middleware exemptions."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.collector import TelemetryCollector
from cloudforge.telemetry.runtime_metrics import RuntimeMetrics


def test_collector_renders_gauges_and_shed() -> None:
    collector = TelemetryCollector(
        gauge_provider=lambda: RuntimeMetrics(
            cpu_usage_usec=123,
            memory_working_set_bytes=456,
            cpu_quota_cores=2.0,
            memory_limit_bytes=1024,
        )
    )
    collector.record("fastapi", "GET", "/health")
    collector.record_shed()
    text = collector.render_prometheus_metrics()
    assert 'route="/health"' in text
    assert "cloudforge_requests_shed_total 1" in text
    assert "cloudforge_pod_cpu_usage_usec 123" in text
    assert "cloudforge_pod_memory_working_set_bytes 456" in text
    assert "cloudforge_pod_cpu_quota_cores 2.0" in text
    assert "cloudforge_pod_memory_limit_bytes 1024" in text


def test_middleware_sheds_and_metrics_remains_reachable() -> None:
    app = FastAPI()
    collector = TelemetryCollector(gauge_provider=lambda: RuntimeMetrics())
    app.add_middleware(
        CloudForgeASGIMiddleware,
        collector=collector,
        admission_checker=lambda route_id: False,
        exclude_prefixes=("/internal/",),
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/internal/status")
    def internal() -> dict[str, str]:
        return {"ok": "yes"}

    client = TestClient(app)
    rejected = client.get("/health")
    assert rejected.status_code == 429
    assert rejected.headers["retry-after"] == "5"

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "cloudforge_requests_shed_total 1" in metrics.text
    assert "cloudforge_route_requests_total" in metrics.text

    internal_response = client.get("/internal/status")
    assert internal_response.status_code == 200
