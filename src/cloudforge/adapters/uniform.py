"""Uniform priors for adapters that do not yet have validated AST weights."""

from __future__ import annotations

import hashlib

from cloudforge.config import load_defaults
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FeatureTrace,
    RouteRecord,
)

_ZERO_TRACE = FeatureTrace(
    loop_depth_weights=0.0,
    crypto_calls=0,
    sync_serialization_calls=0,
    collection_allocations=0,
    file_buffer_reads=0,
    orm_materializations=0,
    call_graph_depth=0,
)


def uniform_prior_values() -> tuple[float, float]:
    """Return the approved CPU-seconds/request and byte-seconds/request priors."""
    calibration = load_defaults().calibration
    return float(calibration.w_cpu_uniform), float(calibration.w_mem_uniform)


def uniform_route(
    *,
    framework: str,
    path: str,
    handler_name: str,
    source_file: str,
    adapter_id: str,
    adapter_version: str,
    discovery_source: str = "uniform",
    method: str = "GET",
) -> RouteRecord:
    """Build one honestly tagged uniform-prior route."""
    w_cpu, w_mem = uniform_prior_values()
    normalized_path = path if path.startswith("/") else f"/{path}"
    route_id = f"{framework}:{method.upper()}:{normalized_path}"
    digest = hashlib.sha256(
        f"{adapter_id}:{adapter_version}:{framework}:{method.upper()}:{normalized_path}".encode()
    ).hexdigest()
    return RouteRecord(
        route_id=route_id,
        framework=framework,  # type: ignore[arg-type]
        method=method.upper(),
        path=normalized_path,
        handler_name=handler_name,
        source_file=source_file,
        ast_hash=digest,
        env_keys=[],
        static_cpu_score=1.0,
        static_mem_score=1.0,
        w_cpu_static=w_cpu,
        w_mem_static=w_mem,
        feature_trace=_ZERO_TRACE,
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        adapter_id=adapter_id,
        adapter_version=adapter_version,
        discovery_source=discovery_source,  # type: ignore[arg-type]
        prior_kind="uniform_prior",
        w_cpu_uniform=w_cpu,
        w_mem_uniform=w_mem,
    )
