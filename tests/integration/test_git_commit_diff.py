"""Integration test for commit-aware Git AST diffing via git archive."""

from __future__ import annotations

import subprocess
from pathlib import Path

from cloudforge.ast_intel.diff_engine import diff_git_commits


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def test_diff_git_commits_end_to_end(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@cloudforge.local")
    _git(repo, "config", "user.name", "CloudForge Test")

    (repo / "lib.py").write_text("def work(n: int) -> int:\n    return n\n", encoding="utf-8")
    (repo / "app.py").write_text(
        """
from fastapi import FastAPI
from lib import work

app = FastAPI()

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/work")
def do_work():
    return {"r": work(10)}
""",
        encoding="utf-8",
    )
    _git(repo, "add", "lib.py", "app.py")
    _git(repo, "commit", "-m", "commit 1")
    c1 = _git(repo, "rev-parse", "HEAD")

    (repo / "lib.py").write_text(
        "def work(n: int) -> int:\n    return sum(i * i for i in range(n))\n",
        encoding="utf-8",
    )
    _git(repo, "add", "lib.py")
    _git(repo, "commit", "-m", "commit 2")
    c2 = _git(repo, "rev-parse", "HEAD")

    diff = diff_git_commits(repo, c1, c2)
    assert diff.base_commit == c1
    assert diff.target_commit == c2
    assert diff.reprofile_route_ids == ["fastapi:GET:/work"]
    assert diff.unchanged_route_ids == ["fastapi:GET:/health"]
    assert diff.entries[0].change_type == "downstream_changed"
