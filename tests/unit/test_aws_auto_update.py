"""Automatic host updates: deploy-aws.yml, github-deploy.yaml and update.sh --released."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(sys.platform == "win32", reason="host scripts need bash"),
]

ROOT = Path(__file__).resolve().parents[2]

FAKES = {
    "id": "echo 0",
    "curl": "echo test-region",
    "chown": 'printf "%s\\n" "$*" >> "$FAKE_LOG.chown"',
    "runuser": 'shift 3; exec "$@"',
    "aws": (
        '[ -s "$FAKE_RELEASE" ] && exec cat "$FAKE_RELEASE"\n'
        "echo ParameterNotFound >&2; exit 254"
    ),
    "docker": (
        'case "$*" in *" ps "*) echo api ;; *" exec "*) echo "${FAKE_ACTIVE:-0}" ;; esac'
    ),
}


class Host:
    """A checkout with real update scripts, but with setup and backups stubbed."""

    def __init__(self, root: Path) -> None:
        self.origin, self.checkout = root / "origin", root / "checkout"
        self.log, self.release = root / "log", root / "release"
        self.state = root / "state" / "deployed"
        binaries = root / "bin"
        binaries.mkdir()
        for name, body in FAKES.items():
            (binaries / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
            (binaries / name).chmod(0o755)
        self.environ = {
            **os.environ,
            "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
            "FAKE_RELEASE": str(self.release),
            "FAKE_LOG": str(self.log),
            "CLOUDFORGE_STATE_DIR": str(self.state.parent),
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        }
        scripts = self.origin / "scripts" / "aws"
        scripts.mkdir(parents=True)
        for name in ("lib.sh", "update.sh"):
            shutil.copy(ROOT / "scripts" / "aws" / name, scripts / name)
        for name in ("bootstrap", "backup"):
            stub = f'echo {name} >> "$FAKE_LOG"\n[ "$FAKE_FAIL" != {name} ]\n'
            (scripts / f"{name}.sh").write_text(stub, encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.first = self.commit("first")
        self.git("clone", "-q", str(self.origin), str(self.checkout))

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.origin, env=self.environ,
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout.strip()

    def commit(self, message: str) -> str:
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def update(self, commit: str = "", **environ: str) -> subprocess.CompletedProcess[str]:
        self.release.write_text(commit, encoding="utf-8")
        self.log.write_text("", encoding="utf-8")
        return subprocess.run(
            ["bash", str(self.checkout / "scripts" / "aws" / "update.sh"), "--released"],
            env={**self.environ, "FAKE_FAIL": "", **environ},
            capture_output=True, text=True, check=False, timeout=30,
        )

    def steps(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").split()


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path)


def test_released_commit_is_installed_once(host: Host) -> None:
    second = host.commit("second")
    host.commit("not released yet")

    result = host.update(second)
    assert result.returncode == 0, result.stderr
    assert host.steps() == ["backup", "bootstrap"]
    assert host.state.read_text(encoding="utf-8").strip() == second

    # The next start of the server, and a late release of an older commit.
    for commit in (second, host.first):
        assert host.update(commit).returncode == 0
        assert host.steps() == []


def test_files_an_older_root_update_left_are_given_back(host: Host) -> None:
    secret = host.checkout / "deploy" / "aws" / ".env"
    secret.parent.mkdir(parents=True)
    secret.write_text("KEY=value\n", encoding="utf-8")
    assert host.update(host.first).returncode == 0
    calls = Path(f"{host.log}.chown").read_text(encoding="utf-8")
    assert f"{host.checkout}/.git" in calls
    assert {"scripts/aws", "scripts/aws/lib.sh"} <= set(calls.split())
    assert ".env" not in calls
    assert all("--from=root" in line for line in calls.splitlines())


def test_nothing_happens_before_the_first_release(host: Host) -> None:
    result = host.update()
    assert result.returncode == 0, result.stderr
    assert host.steps() == []


def test_a_failed_update_is_tried_again(host: Host) -> None:
    second = host.commit("second")
    assert host.update(second, FAKE_FAIL="bootstrap").returncode != 0
    assert host.update(second).returncode == 0
    assert host.steps() == ["backup", "bootstrap"]


def test_only_commits_on_main_are_installed(host: Host) -> None:
    host.git("checkout", "-q", "-b", "other")
    other = host.commit("other")
    for commit in (other, "main; touch /tmp/x"):
        assert host.update(commit).returncode != 0
        assert host.steps() == []


@pytest.mark.parametrize(("active", "allowed"), [("0", True), ("2", False)])
def test_restart_waits_for_running_work(host: Host, active: str, allowed: bool) -> None:
    library = ROOT / "scripts" / "aws" / "lib.sh"
    result = subprocess.run(
        ["bash", "-c", f'set -euo pipefail; . "{library}"; wait_until_idle'],
        env={**host.environ, "FAKE_ACTIVE": active,
             "CLOUDFORGE_IDLE_CHECKS": "2", "CLOUDFORGE_IDLE_SECONDS": "0"},
        capture_output=True, text=True, check=False, timeout=30,
    )
    assert (result.returncode == 0) is allowed, result.stderr


def test_bootstrap_waits_between_building_and_restarting() -> None:
    text = (ROOT / "scripts" / "aws" / "bootstrap.sh").read_text(encoding="utf-8")
    assert "compose build\nwait_until_idle\ncompose up -d\n" in text


class _Loader(yaml.SafeLoader):
    """Reads CloudFormation's own tags as plain values."""


_Loader.add_multi_constructor(
    "!",
    lambda loader, _tag, node: (
        loader.construct_sequence(node, deep=True)
        if isinstance(node, yaml.SequenceNode)
        else loader.construct_scalar(node)
    ),
)


def test_github_role_can_only_start_the_update() -> None:
    template = ROOT / "deploy" / "aws" / "github-deploy.yaml"
    resources = yaml.load(template.read_text(encoding="utf-8"), _Loader)["Resources"]
    role = resources["DeployRole"]["Properties"]
    trust = role["AssumeRolePolicyDocument"]["Statement"][0]["Condition"]
    assert trust["StringEquals"]["token.actions.githubusercontent.com:sub"] == "GitHubSubject"

    for statement in role["Policies"][0]["PolicyDocument"]["Statement"]:
        if statement["Resource"] == "*":
            assert statement["Action"] == ["ssm:GetCommandInvocation", "ec2:DescribeInstances"]
    assert "parameters" not in resources["UpdateDocument"]["Properties"]["Content"]


def test_workflow_ignores_pull_requests_and_failed_checks() -> None:
    path = ROOT / ".github" / "workflows" / "deploy-aws.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    condition = workflow["jobs"]["deploy"]["if"]
    assert "workflow_run.event == 'push'" in condition
    assert "workflow_run.conclusion == 'success'" in condition
    assert workflow["permissions"] == {"id-token": "write"}
    ci = yaml.safe_load((path.parent / "ci.yml").read_text(encoding="utf-8"))
    assert workflow[True]["workflow_run"]["workflows"] == [ci["name"]]
