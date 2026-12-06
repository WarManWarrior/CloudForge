"""Spring Boot annotation discovery, actuator seed, and warmup."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.discovery import discover_spring_routes
from cloudforge.adapters.registry import build_plan
from cloudforge.adapters.spring_boot import spring_java_version
from cloudforge.contracts.models import CompilerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "07_spring_boot_no_dockerfile"


def test_spring_actuator_health_is_seeded() -> None:
    routes = discover_spring_routes(FIXTURE)
    assert ("GET", "/actuator/health", "actuator") in routes


def test_spring_java_version_and_plan() -> None:
    assert spring_java_version(FIXTURE) == "21"
    config = CompilerConfig(app_name="spring-test", framework="spring", port=8080)
    plan = build_plan(config, FIXTURE)
    assert plan.template_name == "Dockerfile.spring.j2"
    assert plan.warmup_seconds == 45.0
    assert plan.health_path == "/actuator/health"
    assert plan.context["build_tool"] == "maven"
    assert plan.context["java_version"] == "21"
