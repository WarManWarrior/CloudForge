"""Docker smoke test for the Gate A profiler loop (not part of unit CI)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cloudforge.contracts.models import GateManifest
from cloudforge.sandbox.profiler import MAX_CPU_CAP, docker_ncpu, profile_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = REPO_ROOT / "corpus"


@pytest.mark.integration
@pytest.mark.docker
def test_two_route_five_repetition_profiler_smoke() -> None:
    if shutil.which("docker") is None or shutil.which("k6") is None:
        pytest.skip("Docker and k6 are required for the Gate A smoke test")
    try:
        ncpu = docker_ncpu()
    except Exception:
        pytest.skip("Docker daemon is unavailable")
    manifest = GateManifest.model_validate(
        json.loads((CORPUS / "gate_manifest.json").read_text(encoding="utf-8"))
    )
    specs = [spec for spec in manifest.routes if spec.framework == "fastapi"][:2]
    smoke_manifest = manifest.model_copy(update={"routes": specs, "n_routes": len(specs)})
    if ncpu < 4:
        pytest.skip(f"Docker NCPU={ncpu}; Gate A requires at least 4")

    records = profile_corpus(
        smoke_manifest,
        CORPUS,
        attempt_id="smoke-two-route",
        repetitions=5,
        duration_seconds=2,
        cpus=min(MAX_CPU_CAP, float(ncpu)),
        k6_script=CORPUS / "k6" / "probe_route.js",
        image_tag_suffix="gate-a-smoke",
        probe_path="/health",
    )

    assert len(records) == 10
    for route_id in {record.route_id for record in records}:
        route_records = [record for record in records if record.route_id == route_id]
        assert [record.repetition for record in route_records] == [0, 1, 2, 3, 4]
        assert all(record.http_error_count == 0 for record in route_records)
        assert all(record.nr_periods_delta > 0 for record in route_records)
        assert all(
            record.nr_throttled_delta / record.nr_periods_delta <= 0.05
            for record in route_records
        )
        assert all(record.attempt_id == "smoke-two-route" for record in route_records)
        assert all(len(record.k6_script_sha256) == 64 for record in route_records)
