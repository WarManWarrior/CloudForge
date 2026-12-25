"""kubeconform retries failed schema downloads, and only those."""

from __future__ import annotations

import subprocess

import pytest

from cloudforge.compiler import validators

pytestmark = pytest.mark.unit

DOWNLOAD_ERROR = "Secret demo failed validation: failed downloading schema at https://example.test/secret-v1.json"


@pytest.fixture
def run_with(monkeypatch, tmp_path):
    monkeypatch.setattr(validators.shutil, "which", lambda _name: "/usr/bin/kubeconform")
    monkeypatch.setattr(validators, "_CACHE_DIR", tmp_path / "cache")
    sleeps: list[float] = []
    monkeypatch.setattr(validators.time, "sleep", sleeps.append)

    def _run(*results):
        pending = list(results)

        def fake_run(command, **_kwargs):
            result = pending.pop(0)
            if isinstance(result, Exception):
                raise result
            code, output = result
            return subprocess.CompletedProcess(command, code, stdout=output, stderr="")

        monkeypatch.setattr(validators.subprocess, "run", fake_run)
        ok, output = validators.validate_k8s_kubeconform(["kind: Secret"])
        return ok, output, len(results) - len(pending), sleeps

    return _run


def test_failed_schema_download_is_retried(run_with):
    ok, output, attempts, sleeps = run_with((1, DOWNLOAD_ERROR), (0, "Valid: 1"))
    assert (ok, output, attempts) == (True, "Valid: 1", 2)
    assert sleeps == [0, 2]


def test_download_that_keeps_failing_still_fails(run_with):
    ok, output, attempts, _ = run_with(*[(1, DOWNLOAD_ERROR)] * 4)
    assert (ok, output, attempts) == (False, DOWNLOAD_ERROR, 3)


def test_invalid_manifest_is_not_retried(run_with):
    ok, _, attempts, _ = run_with((1, "Secret demo is invalid: bad field"), (0, "Valid: 1"))
    assert (ok, attempts) == (False, 1)


def test_timeout_is_retried_once(run_with):
    timeout = subprocess.TimeoutExpired("kubeconform", 1)
    ok, output, attempts, _ = run_with(timeout, timeout, (0, "Valid: 1"))
    assert (ok, attempts) == (False, 2)
    assert "timed out" in output
