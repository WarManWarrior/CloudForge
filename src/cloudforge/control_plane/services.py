"""GitHub onboarding, repository detection, and PR creation services."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx

from cloudforge.control_plane.security import validate_github_url
from cloudforge.onboarding.tiers import classify_repository

logger = logging.getLogger(__name__)

_CLONE_AUTH_HEADER_RE = re.compile(r"(?i)(authorization:\s*bearer\s+)\S+")
_CLONE_URL_CREDENTIAL_RE = re.compile(r"(https?://)[^/@\s]+@")
_CLONE_TOKEN_RE = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{40,}"
    r"|sk-[A-Za-z0-9_-]{20,})\b"
)

SUPPORTED_FRAMEWORKS = ("fastapi", "flask", "express")
_MARKERS = ("pyproject.toml", "requirements.txt", "app.py", "main.py", "manage.py", "package.json")


def _contains(path: Path, needle: str) -> bool:
    try:
        return needle.lower() in path.read_text(encoding="utf-8-sig", errors="ignore").lower()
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
        text = pyproject.read_text(encoding="utf-8-sig", errors="ignore").lower()
        if "fastapi" in text:
            frameworks.append("fastapi")
        if "flask" in text:
            frameworks.append("flask")
    for candidate in ("app.py", "main.py", "manage.py"):
        source = path / candidate
        if source.exists():
            text = source.read_text(encoding="utf-8-sig", errors="ignore").lower()
            if "fastapi(" in text or "from fastapi" in text:
                frameworks.append("fastapi")
            if "flask(" in text or "from flask" in text:
                frameworks.append("flask")
    package = path / "package.json"
    if package.exists():
        text = package.read_text(encoding="utf-8-sig", errors="ignore").lower()
        if '"express"' in text or "express:" in text:
            frameworks.append("express")
        elif '"react"' in text or "react:" in text:
            frameworks.append("react")
    return sorted(set(frameworks))


def detect_repository(repo_path: Path) -> dict[str, Any]:
    """Return deterministic compatibility plus tier/diagnostic data.

    The legacy keys (``supported``, ``framework``, ``candidates``,
    ``needs_selection``, ``reason``) remain present; the onboarding profile adds
    ``support_tier``, manager, ports, backing services, and diagnostics.
    """
    return classify_repository(Path(repo_path)).to_compatibility()


def _redact_clone_output(text: str, pat: str | None) -> str:
    """Strip PATs and credential-shaped values from git diagnostics."""

    cleaned = text or ""
    if pat:
        cleaned = cleaned.replace(pat, "***")
    cleaned = _CLONE_AUTH_HEADER_RE.sub(r"\1***", cleaned)
    cleaned = _CLONE_URL_CREDENTIAL_RE.sub(r"\1***@", cleaned)
    cleaned = _CLONE_TOKEN_RE.sub("***", cleaned)
    return cleaned


def _clone_env(pat: str | None) -> dict[str, str]:
    """Build a clean git environment; inherited config/auth overrides are dropped."""

    env = os.environ.copy()
    for key in list(env):
        if (
            key in {
                "GIT_CONFIG_COUNT",
                "GIT_CONFIG_PARAMETERS",
                "GIT_ASKPASS",
                "SSH_ASKPASS",
                "GIT_SSH",
                "GIT_SSH_COMMAND",
            }
            or key.startswith("GIT_CONFIG_KEY_")
            or key.startswith("GIT_CONFIG_VALUE_")
        ):
            env.pop(key, None)
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GCM_INTERACTIVE": "never",
        }
    )
    if pat:
        # Keep the PAT out of argv; pass it as an ephemeral git config env value.
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraHeader"
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Bearer {pat}"
    return env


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
    env = _clone_env(pat)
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
        proc = subprocess.run(
            command,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        logger.error("git executable not found while cloning %s", canonical)
        raise ValueError("repository clone failed: git is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        logger.warning("repository clone timed out for %s after %ss", canonical, timeout)
        raise ValueError("repository clone timed out") from exc
    except OSError as exc:
        logger.error(
            "git clone could not start for %s: %s", canonical, type(exc).__name__
        )
        raise ValueError("repository clone failed") from exc
    if proc.returncode != 0:
        detail = _redact_clone_output(
            ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip(), pat
        )[:2000]
        logger.warning(
            "git clone failed for %s (exit %s): %s",
            canonical,
            proc.returncode,
            detail or "no output",
        )
        raise ValueError("repository clone failed; check visibility and URL")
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
