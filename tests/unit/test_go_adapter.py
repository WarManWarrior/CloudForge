"""Go adapter: tree-sitter/regex discovery and native template plan."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.discovery import discover_go_routes
from cloudforge.adapters.go_http import go_version
from cloudforge.adapters.registry import build_plan
from cloudforge.contracts.models import CompilerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "08_go_http_no_dockerfile"


def test_go_route_discovery() -> None:
    routes = discover_go_routes(FIXTURE)
    assert ("GET", "/healthz", "go_handler") in routes


def test_go_version_and_plan() -> None:
    assert go_version(FIXTURE) == "1.22"
    config = CompilerConfig(app_name="go-test", framework="go", port=8080)
    plan = build_plan(config, FIXTURE)
    assert plan.template_name == "Dockerfile.go.j2"
    assert plan.context["go_version"] == "1.22"
    assert plan.context["cmd"] == ["/app/server"]
