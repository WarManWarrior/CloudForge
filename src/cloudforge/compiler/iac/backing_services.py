"""Map detected backing services to Terraform/Helm data toggles."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cloudforge.contracts.models import BackingServiceInput

_PORTS = {"redis": 6379, "valkey": 6379, "postgres": 5432, "mongodb": 27017}


@dataclass(frozen=True)
class DataServices:
    redis: bool = False
    redis_engine: str = "redis"
    postgres: bool = False
    mongodb: bool = False

    @property
    def redis_port(self) -> int:
        return 6379 if self.redis_engine == "redis" else 6380

    @property
    def ports(self) -> dict[str, int]:
        values: dict[str, int] = {}
        if self.redis:
            values[self.redis_engine] = self.redis_port
        if self.postgres:
            values["postgres"] = 5432
        if self.mongodb:
            values["mongodb"] = 27017
        return values


def from_inputs(services: Iterable[BackingServiceInput]) -> DataServices:
    redis = False
    engine = "redis"
    postgres = False
    mongodb = False
    for service in services:
        if service.name == "redis":
            redis = True
            if service.engine == "valkey":
                engine = "valkey"
        elif service.name == "postgres":
            postgres = True
        elif service.name == "mongodb":
            mongodb = True
    return DataServices(
        redis=redis,
        redis_engine=engine,
        postgres=postgres,
        mongodb=mongodb,
    )


def from_dicts(services: Iterable[dict[str, object]]) -> DataServices:
    parsed: list[BackingServiceInput] = []
    for item in services:
        try:
            parsed.append(BackingServiceInput.model_validate(item))
        except Exception:
            continue
    return from_inputs(parsed)


__all__ = ["DataServices", "from_dicts", "from_inputs"]
