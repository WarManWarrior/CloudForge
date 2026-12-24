"""Regression tests for GitHub repository cloning and API runtime prerequisites."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from cloudforge.control_plane.security import validate_github_url
from cloudforge.control_plane.services import clone_repository

REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_URL = "https://github.com/neonmeta07/cloudforge-control-plane-api.git"
CANONICAL = "https://github.com/neonmeta07/cloudforge-control-plane-api"


@pytest.mark.parametrize(
    "url",
    [
        PUBLIC_URL,
        PUBLIC_URL + "/",
        CANONICAL,
        CANONICAL + "/",
        "https://github.com/neonmeta07/cloudforge-control-plane-api.git/",
    ],
)
def test_validate_github_url_normalizes_git_suffix_and_trailing_slash(url: str) -> None:
    assert validate_github_url(url) == (
        "neonmeta07",
        "cloudforge-control-plane-api",
        CANONICAL,
    )


def test_public_clone_uses_clean_env_without_auth_headers(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command, **kwargs):
        calls.append((list(command), dict(kwargs)))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.extraHeader")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "Authorization: Bearer inherited")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "bogus.key")
    monkeypatch.setenv("GIT_ASKPASS", "/bin/false")
    destination = tmp_path / "workspaces" / "project-1"

    result = clone_repository(PUBLIC_URL, destination)

    assert result == CANONICAL
    assert destination.parent.is_dir()
    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[:2] == ["git", "clone"]
    assert command[-2:] == [CANONICAL, str(destination)]
    assert "--" in command
    assert kwargs["check"] is False
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert "shell" not in kwargs
    env = kwargs["env"]
    assert isinstance(env, dict)
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert "GIT_CONFIG_COUNT" not in env
    assert not any(key.startswith("GIT_CONFIG_KEY_") for key in env)
    assert not any(key.startswith("GIT_CONFIG_VALUE_") for key in env)
    assert "GIT_ASKPASS" not in env
    assert not any("Authorization" in value for value in env.values())


def test_pat_is_passed_only_through_ephemeral_git_config(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command, **kwargs):
        calls.append((list(command), dict(kwargs)))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "9")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "bogus")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "bogus")
    pat = "ghp_" + "a" * 36

    clone_repository(PUBLIC_URL, tmp_path / "repo", pat=pat)

    command, kwargs = calls[0]
    assert all(pat not in part for part in command)
    env = kwargs["env"]
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert env["GIT_CONFIG_KEY_0"] == "http.extraHeader"
    assert env["GIT_CONFIG_VALUE_0"] == f"Authorization: Bearer {pat}"
    assert env["GIT_CONFIG_VALUE_0"] != "Authorization: Bearer inherited"


def test_clone_failure_logs_redacted_git_diagnostic(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    pat = "ghp_" + "b" * 36

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            returncode=128,
            stdout="",
            stderr=(
                "fatal: repository not found\n"
                f"Authorization: Bearer {pat}\n"
                f"https://user:{pat}@github.com/owner/repo"
            ),
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with caplog.at_level(logging.WARNING, logger="cloudforge.control_plane.services"):
        with pytest.raises(ValueError, match="repository clone failed") as excinfo:
            clone_repository(PUBLIC_URL, tmp_path / "repo", pat=pat)

    assert pat not in str(excinfo.value)
    assert pat not in caplog.text
    assert "exit 128" in caplog.text
    assert "repository not found" in caplog.text
    assert "***" in caplog.text


def test_missing_git_is_reported_with_a_clear_reason(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    def fake_run(command, **kwargs):
        raise FileNotFoundError(2, "No such file or directory", "git")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with caplog.at_level(logging.ERROR, logger="cloudforge.control_plane.services"):
        with pytest.raises(ValueError, match="git is not installed"):
            clone_repository(PUBLIC_URL, tmp_path / "repo")

    assert "git executable not found" in caplog.text


def test_api_runtime_image_installs_git_and_ca_certificates() -> None:
    dockerfile = (REPO_ROOT / "deploy" / "aws" / "Dockerfile.api").read_text(
        encoding="utf-8"
    )
    runtime = dockerfile.split("FROM python:3.12-slim AS runtime", 1)[1]
    install_lines = [
        line for line in runtime.splitlines() if "apt-get install" in line
    ]
    assert install_lines
    install = " ".join(install_lines)
    assert "git" in install
    assert "ca-certificates" in install
    assert "git --version" in runtime
    assert "USER 10001" in runtime
    assert "ENV HOME=/tmp" in runtime
    assert "ENV TMPDIR=/tmp" in runtime


def test_compose_gives_the_api_writable_workspace_and_tmp() -> None:
    compose = yaml.safe_load(
        (REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml").read_text(
            encoding="utf-8"
        )
    )
    services = compose["services"]
    init_command = "\n".join(services["init-permissions"]["command"])
    assert "chown -R 10001:999" in init_command
    assert "/workspaces" in init_command
    api = services["api"]
    assert api["environment"]["CLOUDFORGE_WORKSPACE_ROOT"] == (
        "/var/lib/cloudforge/workspaces"
    )
    assert "cloudforge-workspaces:/var/lib/cloudforge/workspaces" in api["volumes"]
    assert "/tmp" in api["tmpfs"]
