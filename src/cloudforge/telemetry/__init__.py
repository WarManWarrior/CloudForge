"""Per-framework telemetry middleware (Q-07, autoscaling ownership)."""

from __future__ import annotations

from typing import Any

from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.collector import TelemetryCollector

__all__ = [
    "CloudForgeASGIMiddleware",
    "TelemetryCollector",
    "install_flask_telemetry",
]


def __getattr__(name: str) -> Any:
    """Import the Flask middleware only when explicitly requested.

    Flask is an optional runtime dependency for projects that use the WSGI
    middleware; importing ``cloudforge.telemetry`` in an ASGI-only image must
    not require Flask.
    """
    if name == "install_flask_telemetry":
        from cloudforge.telemetry.wsgi import install_flask_telemetry

        return install_flask_telemetry
    raise AttributeError(name)
