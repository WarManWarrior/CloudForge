"""Frozen 10-route FastAPI validation corpus for Sprint 1 Layer 0 (Q-30)."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="CloudForge Sprint 1 FastAPI Corpus", version="1.0.0")

APP_ENV = os.getenv("APP_ENV", "sprint1-validation")


class EchoPayload(BaseModel):
    message: str
    count: int = 1


def _build_matrix(rows: int, cols: int) -> list[list[int]]:
    matrix: list[list[int]] = []
    for i in range(rows):
        row: list[int] = []
        for j in range(cols):
            row.append((i * 31 + j * 17) % 997)
        matrix.append(row)
    return matrix


def _hash_rounds(seed: bytes, rounds: int) -> str:
    digest = seed
    for _ in range(rounds):
        digest = hashlib.sha256(digest).digest()
    return digest.hex()


def _aggregate_buffer(size_bytes: int) -> dict[str, Any]:
    buf = bytearray(size_bytes)
    step = 4096
    checksum = 0
    for idx in range(0, size_bytes, step):
        buf[idx] = (idx // step) % 251
        checksum += buf[idx]
    return {"bytes": len(buf), "checksum": checksum}


@app.get("/health")
def health() -> dict[str, str]:
    """Trivial health probe."""
    return {"status": "ok", "env": APP_ENV}


@app.get("/static-info")
def static_info() -> dict[str, Any]:
    """Trivial static metadata response."""
    return {"service": "fastapi-corpus", "tier_count": 10, "version": "1.0.0"}


@app.post("/echo-validate")
def echo_validate(payload: EchoPayload) -> dict[str, Any]:
    """Lightweight Pydantic validation and JSON response."""
    return {"echo": payload.message.strip(), "count": payload.count}


@app.get("/json-transform-sm")
def json_transform_sm() -> dict[str, Any]:
    """Small list comprehension and JSON serialization."""
    items = [{"id": i, "val": i * 2} for i in range(60)]
    encoded = json.dumps(items)
    return {"count": len(items), "payload_len": len(encoded)}


@app.get("/json-matrix-md")
def json_matrix_md() -> dict[str, Any]:
    """Medium nested-loop matrix construction and JSON serialization."""
    matrix = _build_matrix(35, 35)
    encoded = json.dumps(matrix)
    return {"rows": len(matrix), "payload_len": len(encoded)}


@app.get("/json-matrix-lg")
def json_matrix_lg() -> dict[str, Any]:
    """Large nested-loop matrix construction and JSON serialization."""
    matrix = _build_matrix(90, 90)
    encoded = json.dumps(matrix)
    return {"rows": len(matrix), "payload_len": len(encoded)}


@app.get("/crypto-hash-light")
def crypto_hash_light() -> dict[str, str]:
    """Light cryptographic hashing loop."""
    return {"digest": _hash_rounds(b"cloudforge-light", 250)}


@app.get("/crypto-pbkdf2-heavy")
def crypto_pbkdf2_heavy() -> dict[str, str]:
    """Heavy CPU-bound PBKDF2-HMAC-SHA256 derivation."""
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        b"cloudforge-sprint1-secret",
        b"cloudforge-salt",
        20000,
    )
    return {"derived": derived.hex()}


@app.get("/buffer-alloc-md")
def buffer_alloc_md() -> dict[str, Any]:
    """Medium in-memory buffer allocation and aggregation (~2 MB)."""
    return _aggregate_buffer(2 * 1024 * 1024)


@app.get("/buffer-alloc-lg")
def buffer_alloc_lg() -> dict[str, Any]:
    """Large in-memory buffer allocation and serialization (~8 MB)."""
    summary = _aggregate_buffer(8 * 1024 * 1024)
    chunks = [summary["checksum"] + i for i in range(1000)]
    encoded = json.dumps({"summary": summary, "sample_len": len(chunks)})
    return {"summary": summary, "encoded_len": len(encoded)}
