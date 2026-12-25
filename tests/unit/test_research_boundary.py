"""One-way research boundary and CLOUDFORGE_ENABLE_RESEARCH_UI toggle."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloudforge.control_plane.app import create_app
from cloudforge.control_plane.chat import _deep_links
from cloudforge.control_plane.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
PACKAGE_ROOT = SRC_ROOT / "cloudforge"

_RESEARCH_PREFIXES = (
    "cloudforge.evaluation",
    "cloudforge.cli.sprint1",
    "cloudforge.cli.evaluate",
    "cloudforge.validation",
    "cloudforge.control_plane.simulations",
    "cloudforge.control_plane.research_routes",
)

# The composition root may import the research layer lazily. The Gate A fallback
# loader is a documented exception: it reads the frozen Gate A fallback plan for
# the production runner, but its scenario helper lives under evaluation/.
_ALLOWED_PRODUCTION_IMPORTS = {
    "cloudforge.control_plane.app",
    "cloudforge.calibration.benchmark",
}


def _module_name(path: Path) -> str:
    relative = path.relative_to(SRC_ROOT).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _is_research(module: str) -> bool:
    return any(
        module == prefix or module.startswith(f"{prefix}.") for prefix in _RESEARCH_PREFIXES
    )


def _imports(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                yield node.module


def test_production_modules_do_not_import_the_research_layer() -> None:
    violations: list[str] = []
    for path in PACKAGE_ROOT.rglob("*.py"):
        module = _module_name(path)
        if module in _ALLOWED_PRODUCTION_IMPORTS or _is_research(module):
            continue
        for imported in _imports(path):
            if _is_research(imported):
                violations.append(f"{module} imports {imported}")
    assert not violations, violations


def test_production_core_does_not_import_research_ui_routes() -> None:
    app_imports = list(_imports(PACKAGE_ROOT / "control_plane" / "app.py"))
    assert "cloudforge.control_plane.app" not in app_imports
    assert "cloudforge.control_plane.simulations" not in app_imports
    assert "cloudforge.control_plane.research_routes" in app_imports


def test_compiler_iac_is_covered_as_production() -> None:
    modules = {
        _module_name(path)
        for path in (PACKAGE_ROOT / "compiler" / "iac").rglob("*.py")
    }
    assert "cloudforge.compiler.iac.bundle" in modules
    assert "cloudforge.compiler.iac.terraform" in modules
    assert not any(_is_research(module) for module in modules)


def _settings(tmp_path: Path, *, research_ui: bool) -> Settings:
    return Settings(
        env="test",
        jwt_secret=SecretStr("j" * 64),
        runner_token=SecretStr("r" * 64),
        cookie_secure=False,
        cors_origins=["https://app.example"],
        db_path=tmp_path / "cloudforge.db",
        artifact_root=tmp_path / "artifacts",
        workspace_root=tmp_path / "workspace",
        evidence_root=REPO_ROOT / "artifacts",
        benchmark_root=REPO_ROOT / "benchmarks",
        runner_url="http://runner:8001",
        runner_mode="simulation",
        chat_provider="fallback",
        auth_rate_limit=100,
        chat_rate_limit=100,
        project_rate_limit=100,
        research_ui=research_ui,
    )


def _authenticated_client(tmp_path: Path, *, research_ui: bool) -> TestClient:
    client = TestClient(create_app(_settings(tmp_path, research_ui=research_ui)))
    password = "correct horse battery"
    assert (
        client.post(
            "/api/auth/register", json={"username": "alice", "password": password}
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/auth/login", json={"username": "alice", "password": password}
        ).status_code
        == 200
    )
    return client


def test_research_routes_return_404_when_disabled(tmp_path: Path) -> None:
    client = _authenticated_client(tmp_path, research_ui=False)
    assert client.get("/api/capabilities").json() == {
        "research_ui": False,
        "live_deployments_enabled": False,
    }
    assert client.get("/api/gates/summary").status_code == 404
    assert client.get("/api/projects/project-1/gates/A").status_code == 404
    assert (
        client.post(
            "/api/simulations/holt",
            json={"scenario": "S1", "app": "fastapi", "arm": "Arm-G", "seed": 1, "ticks": 2},
        ).status_code
        == 404
    )


def test_research_routes_are_available_when_enabled(tmp_path: Path) -> None:
    client = _authenticated_client(tmp_path, research_ui=True)
    assert client.get("/api/capabilities").json() == {
        "research_ui": True,
        "live_deployments_enabled": False,
    }
    assert client.get("/api/gates/summary").status_code == 200


def test_chat_deep_links_omit_evidence_when_research_disabled() -> None:
    context = {
        "project_id": "project-1",
        "run_id": "run-1",
        "research_ui": False,
    }
    links = _deep_links(context)
    assert "/evidence" not in links
    assert "/projects/project-1/routes" in links
