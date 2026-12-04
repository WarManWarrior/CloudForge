"""Unit tests for the Prometheus text scraper."""

from __future__ import annotations

from cloudforge.controller.scrape import delta_counts, parse_metrics

SAMPLE = """
# HELP cloudforge_route_requests_total Total HTTP requests per canonical route.
cloudforge_route_requests_total{framework="fastapi",method="GET",route="/health"} 12
cloudforge_route_requests_total{framework="fastapi",method="GET",route="/pbkdf2"} 34
cloudforge_requests_shed_total 3
cloudforge_pod_cpu_usage_usec 5000000
cloudforge_pod_memory_working_set_bytes 104857600
cloudforge_pod_cpu_quota_cores 2.0
cloudforge_pod_memory_limit_bytes 536870912
"""


def test_parse_route_counters_and_gauges() -> None:
    parsed = parse_metrics(SAMPLE)
    assert parsed.route_counts == {
        "fastapi:GET:/health": 12.0,
        "fastapi:GET:/pbkdf2": 34.0,
    }
    assert parsed.gauges["cpu_usage_usec"] == 5_000_000
    assert parsed.gauges["memory_working_set_bytes"] == 104_857_600
    assert parsed.gauges["cpu_quota_cores"] == 2.0
    assert parsed.gauges["memory_limit_bytes"] == 536_870_912
    assert parsed.gauges["shed_total"] == 3


def test_delta_counts_handles_reset_and_missing() -> None:
    previous = {"fastapi:GET:/health": 10.0, "fastapi:GET:/pbkdf2": 100.0}
    current = {"fastapi:GET:/health": 15.0, "fastapi:GET:/pbkdf2": 2.0}
    assert delta_counts(previous, current) == {
        "fastapi:GET:/health": 5.0,
        "fastapi:GET:/pbkdf2": 0.0,
    }
    assert delta_counts(None, current) == {
        "fastapi:GET:/health": 0.0,
        "fastapi:GET:/pbkdf2": 0.0,
    }


def test_malformed_lines_are_ignored() -> None:
    parsed = parse_metrics("not a metric\ncloudforge_pod_cpu_usage_usec nope\n")
    assert parsed.route_counts == {}
    assert parsed.gauges == {}
