"""Detected backing services map to the approved data toggles/ports."""

from __future__ import annotations

from cloudforge.compiler.iac.backing_services import from_dicts, from_inputs
from cloudforge.contracts.models import BackingServiceInput


def test_valkey_and_standard_ports() -> None:
    data = from_inputs(
        [
            BackingServiceInput(name="redis", engine="valkey"),
            BackingServiceInput(name="postgres"),
            BackingServiceInput(name="mongodb"),
        ]
    )
    assert data.redis is True
    assert data.redis_engine == "valkey"
    assert data.redis_port == 6380
    assert data.postgres is True
    assert data.mongodb is True
    assert data.ports == {"valkey": 6380, "postgres": 5432, "mongodb": 27017}


def test_redis_is_default_and_invalid_dicts_are_ignored() -> None:
    data = from_dicts(
        [
            {"name": "redis", "engine": "redis"},
            {"name": "not-a-service"},
        ]
    )
    assert data.redis is True
    assert data.redis_engine == "redis"
    assert data.ports == {"redis": 6379}
