"""Pure-Python unit tests for K3s observability, fail-closed contexts, and Prometheus config."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import yaml

from cloudforge.k8s.cluster import (
    NODE_A_STANDARD,
    NODE_B_CONSTRAINED,
    compute_pod_boot_latency_seconds,
    validate_local_k3d_context,
)
from cloudforge.k8s.prometheus import generate_prometheus_scrape_config


def test_fail_closed_k3d_context_validation() -> None:
    validate_local_k3d_context("k3d-cloudforge-test")
    with pytest.raises(ValueError, match="non-local Kubernetes context"):
        validate_local_k3d_context("arn:aws:eks:us-east-1:1234:cluster/prod")
    with pytest.raises(ValueError, match="non-local Kubernetes context"):
        validate_local_k3d_context("gke_proj_us-central1_prod")


def test_pod_boot_latency_calculation_and_node_profiles() -> None:
    t0 = datetime(2026, 11, 29, 12, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=14, milliseconds=500)
    assert compute_pod_boot_latency_seconds(t0, t1) == pytest.approx(14.5)
    assert NODE_B_CONSTRAINED.vcpu_count < NODE_A_STANDARD.vcpu_count
    assert NODE_B_CONSTRAINED.throttled_disk is True


def test_prometheus_scrape_config_generation() -> None:
    yml = generate_prometheus_scrape_config(
        namespace="cloudforge-workloads",
        app_name="demo-fastapi",
    )
    parsed = yaml.safe_load(yml)
    assert parsed["global"]["scrape_interval"] == "5s"
    job = parsed["scrape_configs"][0]
    assert job["metrics_path"] == "/metrics"
    assert job["kubernetes_sd_configs"][0]["namespaces"]["names"] == ["cloudforge-workloads"]
