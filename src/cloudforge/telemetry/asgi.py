"""FastAPI ASGI telemetry middleware with pre-dispatch admission hook (Q-07)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from starlette.routing import Match

from cloudforge.telemetry.collector import TelemetryCollector

AdmissionChecker = Callable[[str], bool]
AdmissionReleaser = Callable[[str], None]


class CloudForgeASGIMiddleware:
    """ASGI middleware counting canonical FastAPI routes and exposing /metrics."""

    def __init__(
        self,
        app: Any,
        *,
        collector: TelemetryCollector | None = None,
        admission_checker: AdmissionChecker | None = None,
        admission_releaser: AdmissionReleaser | None = None,
        metrics_path: str = "/metrics",
        exclude_prefixes: tuple[str, ...] = (),
        routes: list[Any] | None = None,
    ) -> None:
        self.app = app
        self.collector = collector or TelemetryCollector()
        self.admission_checker = admission_checker
        self.admission_releaser = admission_releaser
        self.metrics_path = metrics_path
        self.exclude_prefixes = exclude_prefixes
        self.routes = routes if routes is not None else getattr(self.app, "routes", None)
        if self.routes is None:
            self.routes = []

    def _resolve_route_template(self, scope: dict[str, Any]) -> str:
        for route in self.routes:
            match, _ = route.matches(scope)
            if match == Match.FULL:
                path = getattr(route, "path", None)
                if isinstance(path, str):
                    return path
        return "__unmatched__"

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = str(scope.get("method", "GET")).upper()

        # Exclude /metrics from route counting and admission control.
        if path == self.metrics_path and method == "GET":
            body = self.collector.render_prometheus_metrics().encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"text/plain; version=0.0.4; charset=utf-8"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        if any(path.startswith(prefix) for prefix in self.exclude_prefixes):
            await self.app(scope, receive, send)
            return

        template = self._resolve_route_template(scope)
        route_id = f"fastapi:{method}:{template}"

        if self.admission_checker is not None and not self.admission_checker(route_id):
            self.collector.record_shed()
            body = b'{"detail":"Too Many Requests"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", b"5"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        try:
            await self.app(scope, receive, send)
        finally:
            if self.admission_releaser is not None:
                self.admission_releaser(route_id)
            self.collector.record("fastapi", method, template)
