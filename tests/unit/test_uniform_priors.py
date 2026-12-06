"""Uniform priors are honest and match the approved defaults."""

from __future__ import annotations

from cloudforge.adapters.uniform import uniform_prior_values, uniform_route
from cloudforge.config import load_defaults


def test_uniform_priors_match_the_approved_defaults() -> None:
    calibration = load_defaults().calibration
    assert uniform_prior_values() == (
        float(calibration.w_cpu_uniform),
        float(calibration.w_mem_uniform),
    )


def test_uniform_route_is_tagged_and_hash_is_canonical() -> None:
    route = uniform_route(
        framework="go",
        path="healthz",
        handler_name="go_handler",
        source_file="main.go",
        adapter_id="go-http",
        adapter_version="1.0.0",
        discovery_source="tree_sitter_partial",
    )
    assert route.path == "/healthz"
    assert route.prior_kind == "uniform_prior"
    assert route.discovery_source == "tree_sitter_partial"
    assert route.adapter_id == "go-http"
    assert route.w_cpu_static == route.w_cpu_uniform
    assert route.w_mem_static == route.w_mem_uniform
    assert len(route.ast_hash) == 64
