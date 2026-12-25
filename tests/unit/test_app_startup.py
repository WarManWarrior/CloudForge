"""How a repository starts: found by reading its code, never by running it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cloudforge.app_startup import find_missing_imports, find_node_entrypoint, find_python_start
from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.onboarding import classify_repository

FASTAPI_APP = "from fastapi import FastAPI\n{name} = FastAPI()\n"


def write(root: Path, files: dict[str, str]) -> Path:
    for name, content in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("files", "entrypoint", "python_path", "factory"),
    [
        ({"main.py": FASTAPI_APP.format(name="app")}, "main:app", ".", False),
        ({"app/main.py": FASTAPI_APP.format(name="api")}, "app.main:api", ".", False),
        (
            {
                "src/shop/__init__.py": "",
                "src/shop/conf.py": "X = 1\n",
                "src/shop/main.py": "from shop.conf import X\n" + FASTAPI_APP.format(name="app"),
            },
            "shop.main:app",
            "src",
            False,
        ),
        (
            {
                "main.py": "from fastapi import FastAPI\n"
                "def create_app():\n    app = FastAPI()\n    return app\n"
            },
            "main:create_app",
            ".",
            True,
        ),
        (
            {
                "tests/app.py": FASTAPI_APP.format(name="app"),
                "service/server.py": FASTAPI_APP.format(name="app"),
            },
            "service.server:app",
            ".",
            False,
        ),
    ],
)
def test_python_entrypoint_is_found(tmp_path, files, entrypoint, python_path, factory) -> None:
    start = find_python_start(write(tmp_path, files), "fastapi")
    assert start is not None
    assert (start.entrypoint, start.python_path, start.factory) == (
        entrypoint,
        python_path,
        factory,
    )


def test_missing_local_package_is_reported_with_its_line(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "requirements.txt": "fastapi\npyyaml\npsycopg2-binary\n",
            "app.py": (
                "import os\nimport yaml\nimport psycopg2\nfrom starlette.requests import Request\n"
                "try:\n    import orjson\nexcept ImportError:\n    orjson = None\n"
                "from acme.config import load\n"
                "from helpers.gone import x\n" + FASTAPI_APP.format(name="app")
            ),
            "helpers/__init__.py": "",
        },
    )
    start = find_python_start(tmp_path, "fastapi")
    assert start is not None
    warnings = find_missing_imports(tmp_path, start)
    assert len(warnings) == 2
    assert "app.py line 9 imports 'acme'" in warnings[0]
    assert "app.py line 10 imports 'helpers.gone'" in warnings[1]
    assert classify_repository(tmp_path).to_compatibility()["startup_warnings"][:2] == warnings


@pytest.mark.parametrize(
    ("files", "package", "expected"),
    [
        ({"index.js": ""}, {"scripts": {"start": "node index"}}, "index.js"),
        (
            {"src/api.js": ""},
            {"scripts": {"start": "NODE_ENV=production node --enable-source-maps ./src/api.js"}},
            "src/api.js",
        ),
        ({"server.js": ""}, {"main": "server.js"}, "server.js"),
        ({"src/index.js": ""}, {}, "src/index.js"),
        (
            {"tsconfig.json": '{// c\n"compilerOptions": {"outDir": "./out",},}', "src/app.ts": ""},
            {"scripts": {"build": "tsc"}},
            "out/app.js",
        ),
        ({"app.js": ""}, {"scripts": {"start": "node ../../etc/passwd"}}, "app.js"),
    ],
)
def test_node_entrypoint(tmp_path: Path, files, package, expected) -> None:
    assert find_node_entrypoint(write(tmp_path, files), package) == expected


def test_a_database_port_is_not_the_app_port(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "requirements.txt": "fastapi\n",
            "app.py": "import os\nredis = dict(host='r', port=6379)\n"
            "PORT = int(os.getenv('PORT', '9000'))\n" + FASTAPI_APP.format(name="app"),
        },
    )
    profile = classify_repository(tmp_path)
    assert profile.port == 9000
    assert any("health route" in item for item in profile.startup_warnings)


def test_framework_and_manager_use_real_dependencies(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            # Only configures a tool, and mentions django in a comment.
            "pyproject.toml": "# not django\n[tool.ruff]\nline-length = 100\n",
            "requirements.txt": "-r base.txt\n",
            "base.txt": "Flask==3.0\n",
            "app.py": "from flask import Flask\napp = Flask(__name__)\n",
        },
    )
    profile = classify_repository(tmp_path)
    assert (profile.framework, profile.manager) == ("flask", "requirements")


def test_routers_keep_their_own_prefixes(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "app/__init__.py": "",
            "app/core.py": 'API = "/api/v1"\n',
            "app/main.py": (
                "from fastapi import FastAPI\nfrom app.routes import admin, users\n"
                "from .core import API\n" + FASTAPI_APP.format(name="app")
                + 'app.include_router(users, prefix=f"{API}/users")\n'
                'app.include_router(admin, prefix=API + "/admin")\n'
                '@app.api_route("/both", methods=["GET", "POST"])\ndef both(): ...\n'
            ),
            "app/routes.py": (
                "from fastapi import APIRouter\nusers = APIRouter()\nadmin = APIRouter()\n"
                '@users.get("/list")\ndef a(): ...\n@admin.get(path="/stats")\ndef b(): ...\n'
            ),
            "tests/test_x.py": FASTAPI_APP.format(name="app") + '@app.get("/x")\ndef x(): ...\n',
        },
    )
    routes = analyze_repository_full(tmp_path, framework_hint="fastapi").routes
    assert {(route.method, route.path) for route in routes} == {
        ("GET", "/api/v1/users/list"),
        ("GET", "/api/v1/admin/stats"),
        ("GET", "/both"),
        ("POST", "/both"),
    }


def test_env_keys_come_from_every_common_source(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            ".env.example": "PORT=8000\nFROM_EXAMPLE=1\n",
            "app.py": (
                "from os import environ, getenv\nfrom pydantic_settings import BaseSettings\n"
                + FASTAPI_APP.format(name="app")
                + 'A = getenv("A_KEY")\nB = environ["B_KEY"]\n'
                "class Settings(BaseSettings):\n    database_url: str\n"
            ),
        },
    )
    keys = analyze_repository_full(tmp_path, framework_hint="fastapi").env_keys
    assert keys == ["A_KEY", "B_KEY", "DATABASE_URL", "FROM_EXAMPLE"]


def test_package_json_without_start_script_warns(tmp_path: Path) -> None:
    write(tmp_path, {"package.json": json.dumps({"dependencies": {"express": "4"}})})
    warnings = classify_repository(tmp_path).startup_warnings
    assert any("app.js" in item for item in warnings)
