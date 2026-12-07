"""Pod-wait failure diagnostics include kubectl describe events."""

from __future__ import annotations

import subprocess

import pytest

from cloudforge.k8s.cluster import wait_and_measure_pod_boot_latency


def test_wait_timeout_includes_pod_describe(monkeypatch) -> None:
    calls: list[list[str]] = []

    def _run(args, **kwargs):
        calls.append(args)
        verb = args[3]
        if verb == "wait":
            return subprocess.CompletedProcess(
                args, 1, stdout="", stderr="timed out waiting"
            )
        if verb == "get":
            return subprocess.CompletedProcess(
                args, 0, stdout="pod status", stderr=""
            )
        if verb == "describe":
            return subprocess.CompletedProcess(
                args,
                0,
                stdout="Events:\n  CreateContainerConfigError",
                stderr="",
            )
        raise AssertionError(f"unexpected command: {args}")

    monkeypatch.setattr("cloudforge.k8s.cluster.subprocess.run", _run)
    with pytest.raises(RuntimeError) as excinfo:
        wait_and_measure_pod_boot_latency(
            "k3d-diagnostics", "cloudforge-test", "app=x", timeout_seconds=1
        )
    message = str(excinfo.value)
    assert "timed out waiting" in message
    assert "Pod describe" in message
    assert "CreateContainerConfigError" in message
    describe = next(call for call in calls if call[3] == "describe")
    assert describe[4] == "pods"
    assert "app=x" in describe
