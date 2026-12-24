"""Regression tests for BOM-tolerant AST analysis and runner failure logging."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cloudforge.ast_intel.python_analyzer import analyze_python_project
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.control_plane.runner import create_runner_app
from cloudforge.control_plane.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
FASTAPI_BOM_SOURCE = (
    "\ufefffrom fastapi import FastAPI\n"
    "app = FastAPI()\n"
    "\n"
    "@app.get('/health')\n"
    "def health():\n"
    "    return {'ok': True}\n"
)
EXPRESS_BOM_SOURCE = (
    "\ufeffconst express = require('express');\n"
    "const app = express();\n"
    "app.get('/health', (req, res) => res.json({ ok: true }));\n"
)


def test_analyze_python_project_handles_leading_utf8_bom(tmp_path: Path) -> None:
    source = tmp_path / "main.py"
    source.write_text(FASTAPI_BOM_SOURCE, encoding="utf-8")

    routes, helpers, graphs, env_keys = analyze_python_project([source], tmp_path)

    assert helpers == {}
    assert graphs
    assert env_keys == []
    assert [route.route_id for route in routes] == ["fastapi:GET:/health"]


def test_analyze_repository_full_skips_malformed_python_file(tmp_path: Path) -> None:
    (tmp_path / "good.py").write_text(FASTAPI_BOM_SOURCE, encoding="utf-8")
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")

    result = analyze_repository_full(tmp_path, framework_hint="fastapi")

    assert "fastapi" in result.frameworks
    assert any(route.route_id == "fastapi:GET:/health" for route in result.routes)


def test_analyze_repository_full_handles_leading_utf8_bom_in_js(tmp_path: Path) -> None:
    (tmp_path / "app.js").write_text(EXPRESS_BOM_SOURCE, encoding="utf-8")

    result = analyze_repository_full(tmp_path, framework_hint="express")

    assert "express" in result.frameworks
    assert any(
        route.framework == "express" and route.path == "/health"
        for route in result.routes
    )


def test_compose_passes_cfn_template_url_to_runner() -> None:
    compose = yaml.safe_load(
        (REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml").read_text(
            encoding="utf-8"
        )
    )
    expected = (
        "${CLOUDFORGE_CFN_TEMPLATE_URL:?set CLOUDFORGE_CFN_TEMPLATE_URL to the "
        "public S3 template URL}"
    )
    api_env = compose["services"]["api"]["environment"]
    runner_env = compose["services"]["runner"]["environment"]
    assert api_env["CLOUDFORGE_CFN_TEMPLATE_URL"] == expected
    assert runner_env["CLOUDFORGE_CFN_TEMPLATE_URL"] == expected


def test_runner_logs_pipeline_exception_without_tokens(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    settings = Settings(
        env="test",
        jwt_secret=SecretStr("j" * 64),
        runner_token=SecretStr("r" * 64),
    )

    def boom(settings, request):
        raise RuntimeError("pipeline boom")

    monkeypatch.setattr("cloudforge.control_plane.runner.execute_pipeline", boom)
    client = TestClient(create_runner_app(settings))
    payload = {
        "run_id": "run-log-1",
        "project_id": "project-1",
        "owner_id": "owner-1",
        "repo_path": str(tmp_path),
        "repo_url": "https://github.com/owner/repo",
        "framework": "fastapi",
        "mode": "simulation",
    }
    with caplog.at_level(logging.ERROR, logger="cloudforge.runner"):
        response = client.post(
            "/internal/runs",
            json=payload,
            headers={"X-CloudForge-Runner-Token": settings.runner_token_value()},
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "runner pipeline failed"
    assert "runner pipeline failed (run_id=run-log-1)" in caplog.text
    assert "RuntimeError" in caplog.text
    assert settings.runner_token_value() not in caplog.text
    assert settings.runner_token_value() not in response.text
