"""Shared-token authentication for in-cluster control endpoints."""

from __future__ import annotations

import secrets

ADMISSION_TOKEN_ENV = "CF_ADMISSION_TOKEN"
ADMISSION_TOKEN_HEADER = "x-cloudforge-token"


def verify_shared_token(expected: str | None, provided: str | None) -> bool:
    """Constant-time shared-token check that fails closed on empty values."""
    if not expected or not provided:
        return False
    return secrets.compare_digest(expected, provided)


__all__ = [
    "ADMISSION_TOKEN_ENV",
    "ADMISSION_TOKEN_HEADER",
    "verify_shared_token",
]
