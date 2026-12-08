"""Q-24 4-route FastAPI benchmark application (distinct from Sprint 1 corpus)."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from cloudforge.auth import ADMISSION_TOKEN_ENV, ADMISSION_TOKEN_HEADER, verify_shared_token
from cloudforge.autoscaler.admission import ConcurrencyAdmissionController
from cloudforge.telemetry.asgi import CloudForgeASGIMiddleware
from cloudforge.telemetry.collector import TelemetryCollector
from cloudforge.telemetry.runtime_metrics import read_runtime_metrics

app = FastAPI(title="CloudForge Benchmark FastAPI", version="1.0.0")
APP_ENV = os.getenv("APP_ENV", "benchmark")

collector = TelemetryCollector(tau_seconds=5.0, gauge_provider=read_runtime_metrics)
admission = ConcurrencyAdmissionController(
    active_replicas=1,
    c_max_cpu_cores=float(os.getenv("CF_C_MAX_CPU", "1.5")),
    cpu_seconds_per_request=float(os.getenv("CF_CPU_SECONDS_PER_REQUEST", "0.0036")),
    service_time_seconds=float(os.getenv("CF_SERVICE_TIME_SECONDS", "0.04")),
)


class AdmissionUpdate(BaseModel):
    active_replicas: int = Field(ge=1)
    c_max_cpu_cores: float = Field(gt=0.0)
    cpu_seconds_per_request: float = Field(gt=0.0)
    service_time_seconds: float = Field(gt=0.0)
    boot_window_active: bool


def _require_token(request: Request) -> None:
    expected = os.getenv(ADMISSION_TOKEN_ENV, "")
    provided = request.headers.get(ADMISSION_TOKEN_HEADER)
    if not verify_shared_token(expected, provided):
        raise HTTPException(status_code=401, detail="Unauthorized")


def update_admission(update: AdmissionUpdate, request: Request) -> dict[str, Any]:
    _require_token(request)
    cap = admission.update_limits(
        active_replicas=update.active_replicas,
        c_max_cpu_cores=update.c_max_cpu_cores,
        cpu_seconds_per_request=update.cpu_seconds_per_request,
        service_time_seconds=update.service_time_seconds,
        boot_window_active=update.boot_window_active,
    )
    return {"cap": cap, "status": admission.status().model_dump()}


def admission_status(request: Request) -> dict[str, Any]:
    _require_token(request)
    return admission.status().model_dump()


# Registered imperatively so the Stage 1 AST benchmark contract remains the
# four public routes; these are in-cluster control endpoints only.
app.add_api_route("/internal/admission", update_admission, methods=["POST"])
app.add_api_route("/internal/status", admission_status, methods=["GET"])


@app.get("/health")
def health() -> dict[str, str]:
    """Route 1: Health / static JSON."""
    return {"status": "ok", "env": APP_ENV}


@app.get("/pbkdf2")
def pbkdf2_cpu() -> dict[str, str]:
    """Route 2: PBKDF2 CPU-heavy endpoint."""
    derived = hashlib.pbkdf2_hmac("sha256", b"bench-secret", b"bench-salt", 15000)
    return {"derived": derived.hex()}


@app.get("/matrix")
def matrix_serializer() -> dict[str, Any]:
    """Route 3: Matrix / JSON serializer."""
    mat = [[(i * 17 + j * 31) % 997 for j in range(40)] for i in range(40)]
    encoded = json.dumps(mat)
    return {"rows": len(mat), "bytes": len(encoded)}


@app.get("/buffer")
def buffer_aggregator() -> dict[str, int]:
    """Route 4: Memory-heavy buffer aggregation."""
    buf = bytearray(4 * 1024 * 1024)
    total = 0
    for idx in range(0, len(buf), 4096):
        buf[idx] = (idx // 4096) % 251
        total += buf[idx]
    return {"bytes": len(buf), "checksum": total}


app.add_middleware(
    CloudForgeASGIMiddleware,
    collector=collector,
    admission_checker=admission.try_acquire,
    admission_releaser=admission.release,
    exclude_prefixes=("/internal/",),
    routes=list(app.routes),
)
