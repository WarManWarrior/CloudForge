"""Flask WSGI telemetry middleware with pre-dispatch admission hook (Q-07)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from flask import Flask, Response, g, request

from cloudforge.telemetry.collector import TelemetryCollector

AdmissionChecker = Callable[[str], bool]


def install_flask_telemetry(
    app: Flask,
    *,
    collector: TelemetryCollector | None = None,
    admission_checker: AdmissionChecker | None = None,
    metrics_path: str = "/metrics",
) -> TelemetryCollector:
    """Attach pre-dispatch admission, route counting, and /metrics to a Flask app."""
    tel = collector or TelemetryCollector()

    @app.route(metrics_path, methods=["GET"])
    def _cloudforge_metrics() -> Response:
        return Response(
            tel.render_prometheus_metrics(),
            status=200,
            mimetype="text/plain; version=0.0.4",
        )

    @app.before_request
    def _cloudforge_before_request() -> Any:
        if request.path == metrics_path:
            return None
        template = request.url_rule.rule if request.url_rule is not None else "__unmatched__"
        route_id = f"flask:{request.method.upper()}:{template}"
        if admission_checker is not None and not admission_checker(route_id):
            g._cf_shed = True
            return Response(
                '{"detail":"Too Many Requests"}',
                status=429,
                mimetype="application/json",
                headers={"Retry-After": "5"},
            )
        g._cf_shed = False
        return None

    @app.after_request
    def _cloudforge_after_request(response: Response) -> Response:
        if request.path != metrics_path and not getattr(g, "_cf_shed", False):
            template = request.url_rule.rule if request.url_rule is not None else "__unmatched__"
            tel.record("flask", request.method.upper(), template)
        return response

    return tel
