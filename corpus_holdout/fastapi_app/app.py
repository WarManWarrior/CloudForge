"""Unseen 10-route FastAPI holdout validation corpus for Sprint 1 Cycle 2."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="CloudForge Sprint 1 FastAPI Holdout Corpus", version="1.0.0")

APP_ENV = os.getenv("APP_ENV", "sprint1-holdout")


class UserInput(BaseModel):
    username: str
    role: str = "viewer"


def _prime_count(limit: int) -> int:
    count = 0
    for n in range(2, limit):
        is_prime = True
        for d in range(2, int(n**0.5) + 1):
            if n % d == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
    return count


def _sign_rounds(secret: bytes, msg: bytes, rounds: int) -> str:
    tag = msg
    for _ in range(rounds):
        tag = hmac.new(secret, tag, hashlib.sha256).digest()
    return tag.hex()


def _chunk_memory(chunk_bytes: int, repeats: int) -> dict[str, int]:
    total = 0
    for r in range(repeats):
        block = bytearray(chunk_bytes)
        block[0] = r % 251
        total += len(block) + block[0]
    return {"total_bytes": total}


@app.get("/health")
def health() -> dict[str, str]:
    """Readiness probe."""
    return {"status": "ok", "env": APP_ENV}


@app.get("/version")
def version() -> dict[str, str]:
    """Trivial version metadata."""
    return {"api": "holdout-fastapi", "version": "2.0.0"}


@app.post("/user-normalize")
def user_normalize(payload: UserInput) -> dict[str, str]:
    """Lightweight string normalization."""
    return {"username": payload.username.strip().lower(), "role": payload.role.lower()}


@app.get("/csv-format")
def csv_format() -> dict[str, Any]:
    """Single-loop CSV string formatting and JSON wrap."""
    rows = [f"{i},item-{i},{i * 3}" for i in range(80)]
    encoded = json.dumps(rows)
    return {"rows": len(rows), "bytes": len(encoded)}


@app.get("/fibonacci-iter")
def fibonacci_iter() -> dict[str, int]:
    """Iterative loop arithmetic."""
    a, b = 0, 1
    for _ in range(500):
        a, b = b, (a + b) % 1000000007
    return {"fib": a}


@app.get("/prime-sieve")
def prime_sieve() -> dict[str, Any]:
    """Nested-loop prime counting + JSON serialization."""
    primes = _prime_count(1200)
    encoded = json.dumps({"limit": 1200, "primes": primes})
    return {"primes": primes, "len": len(encoded)}


@app.get("/hmac-sign")
def hmac_sign() -> dict[str, str]:
    """Moderate HMAC-SHA256 signing loop."""
    return {"signature": _sign_rounds(b"holdout-key", b"payload", 300)}


@app.get("/scrypt-derive")
def scrypt_derive() -> dict[str, str]:
    """Heavy CPU-bound scrypt key derivation."""
    derived = hashlib.scrypt(
        b"cloudforge-holdout",
        salt=b"holdout-salt",
        n=4096,
        r=8,
        p=1,
    )
    return {"derived": derived.hex()}


@app.get("/chunk-concat-md")
def chunk_concat_md() -> dict[str, int]:
    """Medium memory chunk allocation (~1.5 MB)."""
    return _chunk_memory(512 * 1024, 3)


@app.get("/chunk-concat-lg")
def chunk_concat_lg() -> dict[str, Any]:
    """Large memory chunk allocation + JSON summary (~6 MB)."""
    res = _chunk_memory(1024 * 1024, 6)
    encoded = json.dumps(res)
    return {"total_bytes": res["total_bytes"], "encoded_len": len(encoded)}
