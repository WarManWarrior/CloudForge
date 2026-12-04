"""GitHub onboarding, repository detection, and PR creation services."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import httpx

from cloudforge.control_plane.security import validate_github_url

SUPPORTED_FRAMEWORKS = ("fastapi", "flask", "express")
_MARKERS = ("pyproject.toml", "requirements.txt", "app.py", "main.py", "manage.py", "package.json")


def _contains(path: Path, needle: str) -> bool:
    try:
        return needle.lower() in path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False


def _detect_dir(path: Path) -> list[str]:
    frameworks: list[str] = []
    requirements = path / "requirements.txt"
    pyproject = path / "pyproject.toml"
    if requirements.exists() and _contains(requirements, "fastapi"):
        frameworks.append("fastapi")
    if requirements.exists() and _contains(requirements, "flask"):
        frameworks.append("flask")
    if pyproject.exists():
        text = pyproject.read_text(encoding="utf-8", errors="ignore").lower()
        if "fastapi" in text:
            frameworks.append("fastapi")
        if "flask" in text:
            frameworks.append("flask")
    for candidate in ("app.py", "main.py", "manage.py"):
        source = path / candidate
        if source.exists():
            text = source.read_text(encoding="utf-8", errors="ignore").lower()
            if "fastapi(" in text or "from fastapi" in text:
                frameworks.append("fastapi")
            if "flask(" in text or "from flask" in text:
                frameworks.append("flask")
    package = path / "package.json"
    if package.exists():
        text = package.read_text(encoding="utf-8", errors="ignore").lower()
        if '"express"' in text or "express:" in text:
            frameworks.append("express")
        elif '"react"' in text or "react:" in text:
            frameworks.append("react")
    return sorted(set(frameworks))


def detect_repository(repo_path: Path) -> dict[str, Any]:
    """Return a deterministic compatibility report for a checked-out repository."""
    repo_path = Path(repo_path)
    candidates: list[dict[str, str]] = []
    roots = [repo_path]
    for parent_name in ("apps", "services", "packages", "examples"):
        parent = repo_path / parent_name
        if parent.is_dir():
            roots.extend(sorted(child for child in parent.iterdir() if child.is_dir())[:20])
    for root in roots:
        frameworks = _detect_dir(root)
        for framework in frameworks:
            candidates.append(
                {"framework": framework, "path": str(root.relative_to(repo_path)) or "."}
            )
    unique = {(item["framework"], item["path"]): item for item in candidates}
    candidates = list(unique.values())
    supported = [item for item in candidates if item["framework"] in SUPPORTED_FRAMEWORKS]
    unsupported = [item for item in candidates if item["framework"] not in SUPPORTED_FRAMEWORKS]
    if supported:
        primary = supported[0]["framework"]
        return {
            "supported": True,
            "framework": primary,
            "candidates": candidates,
            "needs_selection": len(supported) > 1,
            "reason": None if len(supported) == 1 else "multiple supported applications detected",
        }
    if unsupported:
        return {
            "supported": False,
            "framework": None,
            "candidates": candidates,
            "needs_selection": False,
            "reason": (
                "pure React/SPA or unsupported framework; "
                "FastAPI, Flask, or Express is required"
            ),
        }
    return {
        "supported": False,
        "framework": None,
        "candidates": [],
        "needs_selection": False,
        "reason": "no FastAPI, Flask, or Express application marker was detected",
    }


def clone_repository(
    repo_url: str,
    destination: Path,
    *,
    pat: str | None = None,
    timeout: int = 120,
) -> str:
    """Shallow-clone a validated GitHub repository without shell interpolation."""
    _, _, canonical = validate_github_url(repo_url)
    destination = Path(destination)
    if destination.exists():
        raise ValueError("clone destination already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"})
    if pat:
        # Keep the PAT out of argv; pass it as an ephemeral git config env value.
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Bearer {pat}"
    command = [
        "git",
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-tags",
        "--filter=blob:none",
        "--",
        canonical,
        str(destination),
    ]
    try:
        subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError("repository clone failed; check visibility and URL") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("repository clone timed out") from exc
    return canonical


class GitHubPRService:
    """Create a pull request with a user-supplied PAT held only in memory."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(timeout=20.0)

    def create_pull_request(
        self,
        repo_url: str,
        pat: str,
        *,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str = "main",
    ) -> str:
        owner, repo, _ = validate_github_url(repo_url)
        response = self._client.post(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            headers={
                "Authorization": f"Bearer {pat}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={"title": title, "body": body, "head": head_branch, "base": base_branch},
        )
        response.raise_for_status()
        payload = response.json()
        return str(payload["html_url"])


def compatibility_json(report: dict[str, Any]) -> str:
    return json.dumps(report, sort_keys=True)
