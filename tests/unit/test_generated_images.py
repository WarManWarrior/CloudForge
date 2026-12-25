"""Generated Dockerfiles and charts start the app that is really there."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from cloudforge.adapters.registry import _python_version
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.compiler.compiler import compile_phase1, compile_phase2
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig


def dockerfile(root: Path, **config) -> str:
    values = {"app_name": "demo", "health_path": "/health", **config}
    compiler_config = CompilerConfig(**values)
    analysis = analyze_repository_full(root, framework_hint=values["framework"])
    return compile_phase1(
        analysis, compiler_config, validate=False, repo_path=root
    ).dockerfile


def test_server_is_installed_only_when_the_repo_does_not_list_it(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("fastapi\n")
    text = dockerfile(
        tmp_path, framework="fastapi", entrypoint="shop.main:make", entrypoint_factory=True,
        python_path="src",
    )
    assert "&& pip install --no-cache-dir uvicorn==" in text
    assert "ENV PYTHONPATH=/app/src" in text
    assert '"shop.main:make", "--factory"' in text
    (tmp_path / "requirements.txt").write_text("fastapi\nuvicorn[standard]\n")
    assert "install --no-cache-dir uvicorn" not in dockerfile(tmp_path, framework="fastapi")


def test_flask_factory_is_called_by_gunicorn(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("flask\n")
    text = dockerfile(
        tmp_path, framework="flask", entrypoint="web:create_app", entrypoint_factory=True
    )
    assert '"web:create_app()"' in text
    assert "install --no-cache-dir gunicorn" in text


def test_node_without_lockfile_or_build_script(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"express": "4"}}))
    text = dockerfile(tmp_path, framework="express", manager="npm", entrypoint="index.js")
    assert "npm install" in text and "npm ci" not in text
    assert "run build" not in text
    assert 'CMD ["node", "index.js"]' in text


def test_go_main_package_in_a_subfolder(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module x\n\ngo 1.22\n")
    folder = tmp_path / "cmd" / "server"
    folder.mkdir(parents=True)
    (folder / "main.go").write_text("package main\nfunc main() {}\n")
    text = dockerfile(tmp_path, framework="go", manager="go_modules")
    assert "-o /out/server ./cmd/server" in text
    assert "/app/server" in text


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [(">=3.8", "3.12"), (">=3.13", "3.13"), (">=3.9,<3.11", "3.10"), ("~=3.11.0", "3.11")],
)
def test_python_version_follows_the_constraint(tmp_path, constraint, expected) -> None:
    (tmp_path / "pyproject.toml").write_text(f'[project]\nrequires-python = "{constraint}"\n')
    assert _python_version(tmp_path) == expected
    (tmp_path / ".python-version").write_text("3.11.9\n")
    assert _python_version(tmp_path) == "3.11"


def test_helm_chart_uses_the_measured_size(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("fastapi\n")
    (tmp_path / "app.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n")
    mib = 1024 * 1024
    bounds = CalibrationBounds(
        c_max_cpu_cores=0.8,
        c_max_mem_bytes=900 * mib,
        m_idle_bytes=100 * mib,
        m_peak_bytes=700 * mib,
        delta_t_boot_seconds=3.0,
        artifact_sha256="a" * 64,
    )
    compiled = compile_phase2(
        analyze_repository_full(tmp_path, framework_hint="fastapi"),
        bounds,
        CompilerConfig(app_name="demo", framework="fastapi", iac_enabled=True),
        validate=False,
        repo_path=tmp_path,
    )
    values = yaml.safe_load(compiled.helm_files["deploy/helm/demo/values.yaml"])
    container = yaml.safe_load(compiled.k8s_deployment)["spec"]["template"]["spec"]["containers"][0]
    assert values["resources"] == container["resources"]
    assert {"name": "PORT", "value": "8000"} in container["env"]
