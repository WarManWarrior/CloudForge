"""Sprint 2 unit tests for Python FastAPI/Flask AST analysis and call graphs."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full


def test_fastapi_router_prefix_and_cross_file_helper(tmp_path: Path) -> None:
    (tmp_path / "services").mkdir()
    (tmp_path / "services" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "services" / "crypto.py").write_text(
        """
import hashlib

def derive_token(raw: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", raw, b"salt", 10000).hex()
""",
        encoding="utf-8",
    )
    (tmp_path / "routes.py").write_text(
        """
from fastapi import APIRouter
from services.crypto import derive_token

router = APIRouter(prefix="/v1")

@router.post("/token")
def issue_token():
    return {"token": derive_token(b"secret")}
""",
        encoding="utf-8",
    )
    (tmp_path / "main.py").write_text(
        """
import os
from fastapi import FastAPI
import routes

app = FastAPI()
SECRET_SALT = os.environ["SECRET_SALT"]
app.include_router(routes, prefix="/api")
""",
        encoding="utf-8",
    )

    res = analyze_repository_full(tmp_path)
    assert "fastapi" in res.frameworks
    assert "SECRET_SALT" in res.env_keys
    by_id = {r.route_id: r for r in res.routes}
    assert "fastapi:POST:/api/v1/token" in by_id
    route = by_id["fastapi:POST:/api/v1/token"]
    assert route.feature_trace.crypto_calls == 3
    assert "services/crypto.py:derive_token" in res.route_call_graphs[route.route_id]


def test_flask_blueprint_and_multi_method_extraction(tmp_path: Path) -> None:
    (tmp_path / "bp.py").write_text(
        """
from flask import Blueprint, jsonify

bp = Blueprint("items", __name__, url_prefix="/items")

@bp.route("/", methods=["GET", "POST"])
def items_root():
    return jsonify({"ok": True})
""",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        """
import os
from flask import Flask
import bp

app = Flask(__name__)
MODE = os.environ.get("FLASK_MODE", "prod")
app.register_blueprint(bp, url_prefix="/api")
""",
        encoding="utf-8",
    )

    res = analyze_repository_full(tmp_path)
    assert "flask" in res.frameworks
    assert "FLASK_MODE" in res.env_keys
    rids = {r.route_id for r in res.routes}
    # Flask replaces the blueprint's own url_prefix with the one given at
    # registration; it doesn't join the two.
    assert {"flask:GET:/api", "flask:POST:/api"} <= rids


def test_python_recursive_helper_cycle_safe(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        """
from fastapi import FastAPI

app = FastAPI()

def ping(n: int) -> int:
    if n <= 0:
        return 0
    return pong(n - 1)

def pong(n: int) -> int:
    if n <= 0:
        return 1
    return ping(n - 1)

@app.get("/cycle")
def run_cycle():
    return {"val": ping(5)}
""",
        encoding="utf-8",
    )

    res = analyze_repository_full(tmp_path)
    assert len(res.routes) == 1
    graph = res.route_call_graphs["fastapi:GET:/cycle"]
    assert "app.py:ping" in graph
    assert "app.py:pong" in graph
