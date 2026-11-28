"""Unit tests for Sprint 1 AST intelligence and pre-registered scoring."""

from __future__ import annotations

import json
from pathlib import Path

from cloudforge.ast_intel.js_analyzer import analyze_express_file
from cloudforge.ast_intel.python_analyzer import analyze_python_file
from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.contracts.models import GateManifest

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_ROOT = REPO_ROOT / "corpus"


def test_corpus_manifest_matches_extracted_routes() -> None:
    manifest = GateManifest.model_validate(
        json.loads((CORPUS_ROOT / "gate_manifest.json").read_text(encoding="utf-8"))
    )
    assert manifest.n_routes == 20
    routes = analyze_repository(CORPUS_ROOT)
    extracted_ids = {r.route_id for r in routes}
    expected_ids = {r.route_id for r in manifest.routes}
    assert extracted_ids == expected_ids


def test_python_ast_hash_stability_across_renames_and_docstrings(tmp_path: Path) -> None:
    src_a = tmp_path / "a.py"
    src_b = tmp_path / "b.py"
    src_a.write_text(
        '''
from fastapi import FastAPI
app = FastAPI()

@app.get("/items")
def get_items(limit: int = 10):
    """Return computed items."""
    total = 0
    for idx in range(limit):
        total += idx
    return {"total": total}
''',
        encoding="utf-8",
    )
    src_b.write_text(
        '''
from fastapi import FastAPI
app = FastAPI()

@app.get("/items")
def fetch_all_items(max_count: int = 10):
    """Different docstring and variable names."""
    acc = 0
    for item_i in range(max_count):
        acc += item_i
    return {"total": acc}
''',
        encoding="utf-8",
    )
    r_a = analyze_python_file(src_a, tmp_path)[0]
    r_b = analyze_python_file(src_b, tmp_path)[0]
    assert r_a.ast_hash == r_b.ast_hash
    assert r_a.static_cpu_score == r_b.static_cpu_score


def test_express_ast_hash_stability_across_renames_and_comments(tmp_path: Path) -> None:
    src_a = tmp_path / "a.js"
    src_b = tmp_path / "b.js"
    src_a.write_text(
        """
const express = require("express");
const app = express();
app.get("/work", (req, res) => {
  // comment A
  let sum = 0;
  for (let i = 0; i < 10; i++) { sum += i; }
  res.json({ sum });
});
""",
        encoding="utf-8",
    )
    src_b.write_text(
        """
const express = require("express");
const app = express();
app.get("/work", (request, response) => {
  /* different comment */
  let accumulator = 0;
  for (let idx = 0; idx < 10; idx++) { accumulator += idx; }
  response.json({ accumulator });
});
""",
        encoding="utf-8",
    )
    r_a = analyze_express_file(src_a, tmp_path)[0]
    r_b = analyze_express_file(src_b, tmp_path)[0]
    assert r_a.ast_hash == r_b.ast_hash
    assert r_a.static_cpu_score == r_b.static_cpu_score


def test_static_cpu_score_monotonicity_across_tiers() -> None:
    routes = {r.route_id: r for r in analyze_repository(CORPUS_ROOT)}
    assert (
        routes["fastapi:GET:/health"].static_cpu_score
        < routes["fastapi:GET:/json-matrix-md"].static_cpu_score
    )
    assert (
        routes["fastapi:GET:/json-transform-sm"].static_cpu_score
        < routes["fastapi:GET:/crypto-pbkdf2-heavy"].static_cpu_score
    )
    assert (
        routes["express:GET:/health"].static_cpu_score
        < routes["express:GET:/json-matrix-md"].static_cpu_score
    )
    assert (
        routes["express:GET:/json-transform-sm"].static_cpu_score
        < routes["express:GET:/crypto-pbkdf2-heavy"].static_cpu_score
    )


def test_holdout_manifest_matches_extracted_routes() -> None:
    holdout_root = REPO_ROOT / "corpus_holdout"
    manifest = GateManifest.model_validate(
        json.loads((holdout_root / "holdout_gate_manifest.json").read_text(encoding="utf-8"))
    )
    assert manifest.n_routes == 20
    routes = analyze_repository(holdout_root)
    assert {r.route_id for r in routes} == {r.route_id for r in manifest.routes}


def test_express_zero_fill_buffer_alloc_increases_cpu_score() -> None:
    holdout_routes = {r.route_id: r for r in analyze_repository(REPO_ROOT / "corpus_holdout")}
    assert (
        holdout_routes["express:GET:/version"].static_cpu_score
        < holdout_routes["express:GET:/chunk-concat-md"].static_cpu_score
    )
    assert (
        holdout_routes["express:GET:/chunk-concat-md"].static_cpu_score
        < holdout_routes["express:GET:/scrypt-derive"].static_cpu_score
    )
    assert holdout_routes["express:GET:/chunk-concat-md"].feature_trace.zero_fill_allocations == 1
