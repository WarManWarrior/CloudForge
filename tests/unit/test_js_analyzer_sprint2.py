"""Sprint 2 unit tests for Express JS/TS Tree-sitter analysis and call graphs."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full


def test_express_router_mount_chained_route_and_imported_helper(tmp_path: Path) -> None:
    (tmp_path / "helpers").mkdir()
    (tmp_path / "helpers" / "hash.js").write_text(
        """
const crypto = require("crypto");
function heavyHash(input) {
  return crypto.pbkdf2Sync(input, "salt", 10000, 32, "sha256").toString("hex");
}
module.exports = { heavyHash };
""",
        encoding="utf-8",
    )
    (tmp_path / "routes").mkdir()
    (tmp_path / "routes" / "users.js").write_text(
        """
const express = require("express");
const { heavyHash } = require("../helpers/hash");
const router = express.Router();

router.route("/profile")
  .get((req, res) => {
    res.json({ ok: true });
  })
  .post((req, res) => {
    res.json({ token: heavyHash("user") });
  });

module.exports = router;
""",
        encoding="utf-8",
    )
    (tmp_path / "app.js").write_text(
        """
const express = require("express");
const usersRouter = require("./routes/users");
const app = express();
const PORT = process.env["APP_PORT"] || 3000;
app.use("/api", usersRouter);
""",
        encoding="utf-8",
    )

    res = analyze_repository_full(tmp_path)
    assert "express" in res.frameworks
    assert "APP_PORT" in res.env_keys
    by_id = {r.route_id: r for r in res.routes}
    assert "express:GET:/api/profile" in by_id
    assert "express:POST:/api/profile" in by_id
    post_route = by_id["express:POST:/api/profile"]
    assert post_route.feature_trace.crypto_calls == 3
    assert "helpers/hash.js:heavyHash" in res.route_call_graphs[post_route.route_id]


def test_express_typescript_and_recursive_cycle_safe(tmp_path: Path) -> None:
    (tmp_path / "server.ts").write_text(
        """
import express from "express";
const app = express();

function alpha(n: number): number {
  if (n <= 0) return 0;
  return beta(n - 1);
}
function beta(n: number): number {
  if (n <= 0) return 1;
  return alpha(n - 1);
}

app.get("/ts-cycle", (req, res) => {
  res.json({ v: alpha(4), env: process.env.NODE_ENV });
});
""",
        encoding="utf-8",
    )

    res = analyze_repository_full(tmp_path)
    assert "NODE_ENV" in res.env_keys
    by_id = {r.route_id: r for r in res.routes}
    assert "express:GET:/ts-cycle" in by_id
    graph = res.route_call_graphs["express:GET:/ts-cycle"]
    assert "server.ts:alpha" in graph
    assert "server.ts:beta" in graph
