"""Sprint 2 unit tests for commit-aware AST diffing and downstream call-graph impact."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.diff_engine import diff_analyses
from cloudforge.ast_intel.scorer import analyze_repository_full


def test_diff_detects_downstream_helper_changes_in_python_and_js(tmp_path: Path) -> None:
    v1 = tmp_path / "v1"
    v2 = tmp_path / "v2"
    for root, helper_body in ((v1, "return x + 1"), (v2, "return x * x + 1")):
        root.mkdir()
        (root / "helpers.py").write_text(
            f"def calc(x: int) -> int:\n    {helper_body}\n",
            encoding="utf-8",
        )
        (root / "app.py").write_text(
            """
from fastapi import FastAPI
from helpers import calc

app = FastAPI()

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/compute")
def compute():
    return {"val": calc(5)}
""",
            encoding="utf-8",
        )
        (root / "js_helper.js").write_text(
            f"function jsCalc(x) {{ {helper_body}; }}\nmodule.exports = {{ jsCalc }};\n",
            encoding="utf-8",
        )
        (root / "server.js").write_text(
            """
const express = require("express");
const { jsCalc } = require("./js_helper");
const app = express();
app.get("/js-health", (req, res) => { res.json({ ok: true }); });
app.get("/js-compute", (req, res) => { res.json({ v: jsCalc(5) }); });
""",
            encoding="utf-8",
        )

    a1 = analyze_repository_full(v1, commit_sha="c1")
    a2 = analyze_repository_full(v2, commit_sha="c2")
    diff = diff_analyses(a1, a2)

    assert set(diff.reprofile_route_ids) == {
        "fastapi:GET:/compute",
        "express:GET:/js-compute",
    }
    assert set(diff.unchanged_route_ids) == {
        "fastapi:GET:/health",
        "express:GET:/js-health",
    }
    entries_by_id = {e.route_id: e for e in diff.entries}
    assert entries_by_id["fastapi:GET:/compute"].change_type == "downstream_changed"
    assert entries_by_id["express:GET:/js-compute"].change_type == "downstream_changed"


def test_diff_detects_added_deleted_and_modified_routes(tmp_path: Path) -> None:
    v1 = tmp_path / "v1"
    v2 = tmp_path / "v2"
    v1.mkdir()
    v2.mkdir()

    (v1 / "app.py").write_text(
        """
from fastapi import FastAPI
app = FastAPI()

@app.get("/keep")
def keep():
    return {"ok": True}

@app.get("/drop")
def drop():
    return {"drop": True}

@app.get("/edit")
def edit():
    return {"v": 1}
""",
        encoding="utf-8",
    )
    (v2 / "app.py").write_text(
        """
from fastapi import FastAPI
app = FastAPI()

@app.get("/keep")
def keep():
    '''Docstring added + formatted'''
    return {"ok": True}

@app.get("/edit")
def edit():
    total = 0
    for i in range(10):
        total += i
    return {"v": total}

@app.get("/new")
def new_route():
    return {"new": True}
""",
        encoding="utf-8",
    )

    diff = diff_analyses(analyze_repository_full(v1), analyze_repository_full(v2))
    assert set(diff.reprofile_route_ids) == {"fastapi:GET:/edit", "fastapi:GET:/new"}
    assert diff.unchanged_route_ids == ["fastapi:GET:/keep"]
    entries = {e.route_id: e.change_type for e in diff.entries}
    assert entries["fastapi:GET:/drop"] == "deleted"
    assert entries["fastapi:GET:/edit"] == "modified"
    assert entries["fastapi:GET:/new"] == "added"
