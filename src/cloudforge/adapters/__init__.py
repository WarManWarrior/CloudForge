"""Capability-based framework adapters (Sprint 11C)."""

from __future__ import annotations

from cloudforge.adapters.base import Adapter, BuildPlan
from cloudforge.adapters.registry import (
    adapter_metadata,
    build_plan,
    get_adapter,
    list_adapters,
    resolve_adapter,
)
from cloudforge.adapters.uniform import uniform_prior_values, uniform_route
from cloudforge.adapters.versions import ADAPTER_VERSIONS, adapter_version

__all__ = [
    "ADAPTER_VERSIONS",
    "Adapter",
    "BuildPlan",
    "adapter_metadata",
    "adapter_version",
    "build_plan",
    "get_adapter",
    "list_adapters",
    "resolve_adapter",
    "uniform_prior_values",
    "uniform_route",
]
