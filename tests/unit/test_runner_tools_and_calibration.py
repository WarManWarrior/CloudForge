"""Regression tests for runner tooling, calibration provenance, and stats API."""

from __future__ import annotations

from pathlib import Path

from cloudforge.calibration.calibrator import calibrate_from_sandbox
from cloudforge.contracts.models import (
    CapacityProbePoint,
    FallbackPlan,
    SandboxCalibrationDataset,
)
from cloudforge.control_plane import runner as runner_module
from cloudforge.sandbox import cgroups

REPO_ROOT = Path(__file__).resolve().parents[2]
TARGET_ROUTES = [
    "fastapi:GET:/",
    "fastapi:GET:/health",
    "fastapi:GET:/compute",
    "fastapi:POST:/payload",
    "fastapi:POST:/analyze/python",
    "fastapi:POST:/analyze/javascript",
    "fastapi:POST:/deployments/plan",
]


def test_runner_image_installs_all_validation_and_profiling_tools() -> None:
    dockerfile = (REPO_ROOT / "deploy" / "aws" / "Dockerfile.runner").read_text(
        encoding="utf-8"
    )
    for tool in (
        "hadolint",
        "kubeconform",
        "terraform",
        "tflint",
        "checkov",
        "helm",
        "k6",
    ):
        assert tool in dockerfile
    for command in (
        "hadolint --version",
        "kubeconform -v",
        "terraform version",
        "tflint --version",
        "checkov --version",
        "helm version --short",
        "k6 version",
        "docker --version",
    ):
        assert command in dockerfile
    assert "sha256sum -c" in dockerfile
    assert "HOME=/tmp" in dockerfile
    assert "TMPDIR=/tmp" in dockerfile


def test_target_repository_routes_get_calibrated_weights_and_hashes() -> None:
    size = len(TARGET_ROUTES)
    x_rates = [
        [1000.0 if c == r else 10.0 for c in range(size)] for r in range(size)
    ]
    x_counts = [[1000 if c == r else 10 for c in range(size)] for r in range(size)]
    y_cpu = [0.25 + 0.05 * r for r in range(size)]
    y_mem = [2_000_000.0 + 250_000.0 * r for r in range(size)]
    dataset = SandboxCalibrationDataset(
        app_name="run-target",
        framework="fastapi",
        probe_path="/health",
        delta_t_boot_seconds=1.75,
        route_ids=TARGET_ROUTES,
        X_cpu_rates=x_rates,
        X_mem_counts=x_counts,
        y_cpu_cores=y_cpu,
        y_mem_byte_seconds=y_mem,
        m_idle_bytes=30_000_000,
        m_peak_bytes=50_000_000,
        windows=[],
        capacity_probes=[
            CapacityProbePoint(
                cfs_cpu_quota_cores=0.5,
                concurrency_vus=4,
                observed_cpu_cores=0.45,
                throttle_ratio=0.01,
                p95_latency_ms=5.0,
                baseline_p95_ms=5.0,
                m_peak_bytes=50_000_000,
            )
        ],
    )

    result = calibrate_from_sandbox(
        dataset,
        [],
        fallback=FallbackPlan(cpu=True, memory=True),
    )

    assert set(result.w_cpu_cal) == set(TARGET_ROUTES)
    assert set(result.w_mem_cal) == set(TARGET_ROUTES)
    assert all(value > 0 for value in result.w_cpu_cal.values())
    assert all(value > 0 for value in result.w_mem_cal.values())
    assert result.c_max_cpu_cores > 0
    assert result.c_max_mem_bytes > 0
    assert result.delta_t_boot_seconds == 1.75
    assert result.bounds.artifact_sha256 is not None
    assert len(result.bounds.artifact_sha256) == 64
    assert result.bounds.calibration_id is not None
    assert result.bounds.calibration_id.startswith("cal-")
    summary = runner_module._calibration_summary(result)
    assert summary["available"] is True
    assert summary["source"] == "stage3b_residual_ridge"
    assert summary["artifact_sha256"] == result.bounds.artifact_sha256
    assert summary["calibration_id"] == result.bounds.calibration_id


def test_cgroups_use_docker_engine_stats_api(monkeypatch) -> None:
    stats_payload = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 12_345_678_900},
            "throttling_data": {"periods": 140, "throttled_periods": 3},
        },
        "memory_stats": {
            "usage": 100_000_000,
            "max_usage": 110_000_000,
            "stats": {"inactive_file": 20_000_000},
        },
    }
    calls: list[str] = []

    def fake_get(path: str, env=None):
        calls.append(path)
        if path == "/info":
            return {"CgroupVersion": "2"}
        if path.startswith("/containers/abc/stats"):
            return stats_payload
        raise AssertionError(path)

    monkeypatch.setattr(cgroups, "_docker_get_json", fake_get)
    env = {"DOCKER_HOST": "tcp://docker-socket-proxy:2375"}

    assert cgroups.verify_container_cgroup_v2("abc", env) == ["cpu", "memory"]
    cpu = cgroups.read_container_cpu_stat("abc", env)
    assert cpu == {
        "usage_usec": 12_345_678,
        "nr_throttled": 3,
        "nr_periods": 140,
    }
    assert cgroups.read_container_mem_bytes("abc", "memory.current", env) == 80_000_000
    assert cgroups.read_container_mem_bytes("abc", "memory.peak", env) == 110_000_000
    assert all("stats" in call or call == "/info" for call in calls)
    assert "/exec" not in " ".join(calls)


def test_sandbox_runner_has_no_docker_exec_fallback() -> None:
    source = (REPO_ROOT / "src" / "cloudforge" / "sandbox" / "runner.py").read_text(
        encoding="utf-8"
    )
    assert '"exec"' not in source
    assert "docker exec" not in source
    assert "prepare_sibling_k6_command" in source  # retained for host k6 tests
