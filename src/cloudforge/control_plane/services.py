"""GitHub onboarding, repository detection, and PR creation services."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from cloudforge.control_plane.db import utcnow_iso
from cloudforge.control_plane.security import validate_github_url
from cloudforge.onboarding.tiers import classify_repository

logger = logging.getLogger(__name__)

_CLONE_AUTH_HEADER_RE = re.compile(r"(?i)(authorization:\s*(?:bearer|basic)\s+)\S+")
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


def detect_repository(
    repo_path: Path, service_path: str | None = None
) -> dict[str, Any]:
    """Return deterministic compatibility plus tier/diagnostic data.

    The legacy keys (``supported``, ``framework``, ``candidates``,
    ``needs_selection``, ``reason``) remain present; the onboarding profile adds
    ``support_tier``, manager, ports, backing services, and diagnostics. A
    chosen service is recorded as ``service_path``.
    """
    report = classify_repository(
        Path(repo_path), service_path=service_path
    ).to_compatibility()
    if service_path is not None:
        report["service_path"] = service_path
    return report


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
        # GitHub documents Basic auth, not Bearer, for Git over HTTPS.
        token = base64.b64encode(f"x-access-token:{pat}".encode()).decode()
        env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {token}"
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


def refresh_repository(
    repo_url: str,
    workspace: Path,
    *,
    pat: str | None = None,
    timeout: int = 120,
) -> str:
    """Fetch and hard-reset an existing checkout to the remote default branch.

    Clones are created shallow and single-branch, so the remote's current
    default branch is fetched explicitly as ``HEAD`` and then checked out via
    ``FETCH_HEAD``. This picks up pushes to GitHub without deleting the project
    or its workspace.
    """

    _, _, canonical = validate_github_url(repo_url)
    workspace = Path(workspace)
    if not workspace.is_dir():
        raise ValueError("repository workspace is missing")
    if not (workspace / ".git").exists():
        # Non-git workspaces (legacy fixtures/tests) have no remote to refresh.
        return canonical
    env = _clone_env(pat)
    commands = (
        (
            "fetch",
            [
                "git",
                "-C",
                str(workspace),
                "fetch",
                "--depth",
                "1",
                "--no-tags",
                "origin",
                "HEAD",
            ],
        ),
        (
            "reset",
            ["git", "-C", str(workspace), "reset", "--hard", "FETCH_HEAD"],
        ),
    )
    for label, command in commands:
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
            logger.error("git executable not found while refreshing %s", canonical)
            raise ValueError("repository refresh failed: git is not installed") from exc
        except subprocess.TimeoutExpired as exc:
            logger.warning("repository refresh %s timed out for %s", label, canonical)
            raise ValueError(f"repository refresh {label} timed out") from exc
        except OSError as exc:
            logger.error(
                "git %s could not start for %s: %s",
                label,
                canonical,
                type(exc).__name__,
            )
            raise ValueError("repository refresh failed") from exc
        if proc.returncode != 0:
            detail = _redact_clone_output(
                ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip(), pat
            )[:1000]
            logger.warning(
                "git %s failed for %s (exit %s): %s",
                label,
                canonical,
                proc.returncode,
                detail or "no output",
            )
            raise ValueError(
                f"repository refresh failed during git {label}: "
                f"{detail or 'no output'}"
            )
    return canonical


class GitHubPRError(RuntimeError):
    """User-safe GitHub pull request failure with an actionable reason."""


def _github_pr_error_message(
    response: httpx.Response,
    pat: str,
    *,
    owner: str,
    repo: str,
) -> str:
    payload: object = None
    try:
        payload = response.json()
    except Exception:
        payload = None
    message = ""
    details: list[str] = []
    if isinstance(payload, dict):
        raw_message = payload.get("message")
        if isinstance(raw_message, str):
            message = raw_message.strip()
        errors = payload.get("errors")
        if isinstance(errors, list):
            for item in errors[:4]:
                if isinstance(item, str) and item.strip():
                    details.append(item.strip())
                elif isinstance(item, dict):
                    field = item.get("field")
                    code = item.get("code")
                    text = item.get("message")
                    parts: list[str] = []
                    if isinstance(text, str) and text.strip():
                        parts.append(text.strip())
                    elif isinstance(code, str) and code.strip():
                        parts.append(code.strip())
                    meta: list[str] = []
                    if isinstance(field, str) and field.strip():
                        meta.append(f"field={field.strip()}")
                    if isinstance(code, str) and code.strip():
                        meta.append(f"code={code.strip()}")
                    if meta and parts:
                        parts[-1] = f"{parts[-1]} ({', '.join(meta)})"
                    if parts:
                        details.append(" ".join(parts))
    if not message:
        excerpt = (response.text or "").strip()[:300]
        message = excerpt or response.reason_phrase or f"HTTP {response.status_code}"
    if details:
        detail_text = "; ".join(details)
        if detail_text.lower() not in message.lower():
            message = f"{message} ({detail_text})"
    status = response.status_code
    if status == 401:
        prefix = "GitHub authentication failed (401)"
        hint = "Check that the PAT is valid and not expired."
    elif status == 403:
        prefix = "GitHub denied the pull request (403)"
        hint = (
            "Check that the PAT has contents, pull-request and workflow write "
            "permissions and is authorized for SSO."
        )
    elif status == 404:
        prefix = "GitHub repository not found or inaccessible (404)"
        hint = (
            f"Check that the project repository URL matches {owner}/{repo} and "
            "that the PAT can access that repository."
        )
    elif status == 422:
        prefix = "GitHub rejected the pull request (422)"
        hint = (
            "Check that the project repository URL matches the PAT's repository, "
            "that the base branch exists, and that the head branch has commits "
            "not yet in the base branch."
        )
    elif status == 429:
        prefix = "GitHub rate-limited the pull request (429)"
        hint = "Wait for the rate limit to reset and try again."
    else:
        prefix = f"GitHub pull request failed ({status})"
        hint = "Check the PAT permissions and repository URL."
    text = f"{prefix}: {message}. {hint}"
    return _redact_clone_output(text, pat)[:2000]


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
        base_branch: str | None = None,
        files: dict[str, str] | None = None,
    ) -> str:
        """Commit ``files`` to ``head_branch`` and open a pull request for it."""

        try:
            owner, repo, _ = validate_github_url(repo_url)
        except ValueError as exc:
            raise GitHubPRError(
                f"Cannot open a pull request for this project repository URL: {exc}"
            ) from exc
        api = _GitHubRepo(self._client, owner, repo, pat)
        if files:
            base_branch = base_branch or str(api.call("GET", "")["default_branch"])
            api.commit_files(head_branch, base_branch, files, message=title)
        payload = {
            "title": title,
            "body": body,
            "head": head_branch,
            "base": base_branch or "main",
        }
        response = api.send("POST", "/pulls", payload)
        if response.status_code == 422 and "already exists" in response.text:
            existing = api.call("GET", f"/pulls?state=open&head={owner}:{head_branch}")
            if isinstance(existing, list) and existing:
                return str(existing[0]["html_url"])
        created = api.parse(response)
        url = created.get("html_url") if isinstance(created, dict) else None
        if not isinstance(url, str) or not url:
            raise GitHubPRError(
                "GitHub API response did not include a pull request URL."
            )
        return url

    def check_pull_request(
        self,
        repo_url: str,
        *,
        head_branch: str,
        files: dict[str, str],
        url: str | None = None,
        pat: str | None = None,
    ) -> dict[str, Any]:
        """Ask GitHub where a pull request stands and compare its files with ours.

        An open pull request is compared on its own branch, a merged one on the
        branch it was merged into, and with no pull request the default branch
        is, since an earlier run may have added the files. Never raises: an
        unreadable repository gives the state ``unknown`` and a note.
        """

        record: dict[str, Any] = {
            "state": "unknown", "url": url, "expected": len(files),
            "missing": [], "changed": [], "note": None,
            "branch": None, "checked_at": utcnow_iso(),
        }
        try:
            owner, repo, _ = validate_github_url(repo_url)
            api = _GitHubRepo(self._client, owner, repo, pat)
            number = url.rstrip("/").rsplit("/", 1)[-1] if url else None
            if number is None:
                found = api.call("GET", f"/pulls?state=all&head={owner}:{head_branch}")
                number = found[0]["number"] if found else None
            if number is None:
                record["state"] = "none"
                ref = "HEAD"
            else:
                pull = api.call("GET", f"/pulls/{int(number)}")
                merged = bool(pull.get("merged_at"))
                record["url"] = pull["html_url"]
                record["state"] = "merged" if merged else pull["state"]
                record["branch"] = pull["base"]["ref"]
                if record["state"] == "closed":
                    return record
                ref = pull["base"]["ref"] if merged else pull["head"]["sha"]
            tree = api.call("GET", f"/git/trees/{quote(ref, safe='')}?recursive=1")
            if tree.get("truncated"):
                record["note"] = "This repository is too large for CloudForge to check each file."
                return record
            present = {item["path"]: item["sha"] for item in tree["tree"]}
            record["missing"] = sorted(path for path in files if path not in present)
            record["changed"] = sorted(
                path for path, content in files.items()
                if path in present and present[path] != _git_blob_sha(content)
            )
        except GitHubPRError:
            record["note"] = (
                "CloudForge couldn't read this repository on GitHub. That happens with "
                "private repositories, or when GitHub's hourly limit is used up."
            )
        except (KeyError, IndexError, TypeError, ValueError):
            record["note"] = "GitHub sent an answer CloudForge couldn't read."
        return record


def _git_blob_sha(content: str) -> str:
    data = content.encode("utf-8")
    # Git's own file id, not a security measure.
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


class _GitHubRepo:
    """The few REST calls needed to put a commit on a branch."""

    def __init__(
        self, client: httpx.Client, owner: str, repo: str, pat: str | None
    ) -> None:
        self._client = client
        self._owner = owner
        self._repo = repo
        self._pat = pat

    def send(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> httpx.Response:
        try:
            return self._client.request(
                method,
                f"https://api.github.com/repos/{self._owner}/{self._repo}{path}",
                headers={
                    **({"Authorization": f"Bearer {self._pat}"} if self._pat else {}),
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
                json=payload,
            )
        except httpx.HTTPError as exc:
            raise GitHubPRError(
                "GitHub API request failed "
                f"({type(exc).__name__}). Check outbound network access to api.github.com."
            ) from exc

    def parse(self, response: httpx.Response) -> Any:
        if response.status_code >= 400:
            raise GitHubPRError(
                _github_pr_error_message(
                    response, self._pat or "", owner=self._owner, repo=self._repo
                )
            )
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubPRError(
                "GitHub API returned an invalid JSON response while creating the pull request."
            ) from exc

    def call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        return self.parse(self.send(method, path, payload))

    def commit_files(
        self, branch: str, base_branch: str, files: dict[str, str], *, message: str
    ) -> None:
        # Building on an existing branch keeps commits someone added to it.
        current = self.send("GET", f"/git/ref/heads/{branch}")
        exists = current.status_code != 404
        ref = (
            self.parse(current)
            if exists
            else self.call("GET", f"/git/ref/heads/{base_branch}")
        )
        parent = ref["object"]["sha"]
        base_tree = self.call("GET", f"/git/commits/{parent}")["tree"]["sha"]
        tree = self.call(
            "POST",
            "/git/trees",
            {
                "base_tree": base_tree,
                "tree": [
                    {"path": path, "mode": "100644", "type": "blob", "content": content}
                    for path, content in sorted(files.items())
                ],
            },
        )
        if tree["sha"] == base_tree:
            return
        commit = self.call(
            "POST",
            "/git/commits",
            {"message": message, "tree": tree["sha"], "parents": [parent]},
        )
        if exists:
            self.call("PATCH", f"/git/refs/heads/{branch}", {"sha": commit["sha"]})
        else:
            self.call(
                "POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit["sha"]}
            )


_PR_FILES = {
    "ci.yml": ".github/workflows/cloudforge-ci.yml",
    "deployment.yaml": "k8s/deployment.yaml",
    "service.yaml": "k8s/service.yaml",
    "configmap.yaml": "k8s/configmap.yaml",
    "networkpolicy.yaml": "k8s/networkpolicy.yaml",
}


def pull_request_files(
    artifacts: list[dict[str, Any]],
    *,
    include_iac: bool,
    service_path: str | None = None,
) -> dict[str, str]:
    """Map a run's artifacts to the repository paths they belong at.

    The Secret manifest is left out so nobody fills it in and commits it. The CI
    workflow builds from the repository root, so it's left out for a service that
    lives in a subfolder.
    """

    folder = f"{service_path.strip('/')}/" if service_path and service_path != "." else ""
    files: dict[str, str] = {}
    for artifact in artifacts:
        name = str(artifact["name"])
        content = str(artifact.get("content") or "")
        if not content:
            continue
        if name in {"Dockerfile", ".dockerignore"}:
            files[f"{folder}{name}"] = content
        elif name in _PR_FILES:
            if not (folder and name == "ci.yml"):
                files[_PR_FILES[name]] = content
        elif artifact.get("path") and include_iac and name != "iac-validation.json":
            files[str(artifact["path"])] = content
    return files


def compatibility_json(report: dict[str, Any]) -> str:
    return json.dumps(report, sort_keys=True)
