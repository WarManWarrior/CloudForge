"""Q-24 4-route FastAPI benchmark application (distinct from Sprint 1 corpus)."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from fastapi import FastAPI

app = FastAPI(title="CloudForge Benchmark FastAPI", version="1.0.0")
APP_ENV = os.getenv("APP_ENV", "benchmark")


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
