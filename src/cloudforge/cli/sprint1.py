"""Sprint 1 Layer 0 runner CLI."""

from __future__ import annotations

import json
from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.calibration.sprint1_gate import evaluate_sprint1_gate
from cloudforge.contracts.models import GateManifest
from cloudforge.sandbox.profiler import profile_corpus
from cloudforge.validation.sprint1_report import generate_sprint1_report


def run_sprint1(repo_root: Path) -> int:
    """Execute Sprint 1 static analysis, empirical profiling, gate check, and reporting."""
    corpus_root = repo_root / "corpus"
    out_dir = repo_root / "artifacts" / "sprint1"
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = GateManifest.model_validate(
        json.loads((corpus_root / "gate_manifest.json").read_text(encoding="utf-8"))
    )
    routes = analyze_repository(corpus_root)
    (out_dir / "static_routes.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in routes], indent=2),
        encoding="utf-8",
    )

    measurements = profile_corpus(manifest, corpus_root, duration_seconds=10, vus=4)
    (out_dir / "raw_measurements.jsonl").write_text(
        "\n".join(m.model_dump_json() for m in measurements) + "\n",
        encoding="utf-8",
    )

    gate_result = evaluate_sprint1_gate(manifest, routes, measurements)
    (out_dir / "sprint1_gate_result.json").write_text(
        gate_result.model_dump_json(indent=2),
        encoding="utf-8",
    )

    report_md = generate_sprint1_report(manifest, routes, measurements, gate_result)
    (out_dir / "sprint1_validation_report.md").write_text(report_md, encoding="utf-8")

    print(
        f"\nSprint 1 Gate: {'PASS' if gate_result.passed else 'FAIL'} | "
        f"rho_cpu={gate_result.spearman_rho_cpu:.4f}, p={gate_result.p_value_cpu:.6g}"
    )
    return 0 if gate_result.passed else 2


def run_sprint1_holdout(repo_root: Path) -> int:
    """Execute Cycle 2 one-shot holdout validation without touching Cycle 1 artifacts."""
    corpus_root = repo_root / "corpus_holdout"
    k6_script = repo_root / "corpus" / "k6" / "probe_route.js"
    out_dir = repo_root / "artifacts" / "sprint1_holdout"
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = GateManifest.model_validate(
        json.loads((corpus_root / "holdout_gate_manifest.json").read_text(encoding="utf-8"))
    )
    routes = analyze_repository(corpus_root)
    (out_dir / "static_routes.json").write_text(
        json.dumps([r.model_dump(mode="json") for r in routes], indent=2),
        encoding="utf-8",
    )

    measurements = profile_corpus(
        manifest,
        corpus_root,
        duration_seconds=10,
        vus=4,
        k6_script=k6_script,
        image_tag_suffix="sprint1-holdout",
    )
    (out_dir / "raw_holdout_measurements.jsonl").write_text(
        "\n".join(m.model_dump_json() for m in measurements) + "\n",
        encoding="utf-8",
    )

    gate_result = evaluate_sprint1_gate(manifest, routes, measurements)
    (out_dir / "sprint1_holdout_gate_result.json").write_text(
        gate_result.model_dump_json(indent=2),
        encoding="utf-8",
    )

    report_md = generate_sprint1_report(manifest, routes, measurements, gate_result)
    (out_dir / "sprint1_holdout_validation_report.md").write_text(report_md, encoding="utf-8")

    print(
        f"\nSprint 1 Holdout Gate: {'PASS' if gate_result.passed else 'FAIL'} | "
        f"rho_cpu={gate_result.spearman_rho_cpu:.4f}, p={gate_result.p_value_cpu:.6g}"
    )
    return 0 if gate_result.passed else 2


if __name__ == "__main__":
    import sys

    root = Path(__file__).resolve().parents[3]
    if "--holdout" in sys.argv:
        raise SystemExit(run_sprint1_holdout(root))
    raise SystemExit(run_sprint1(root))
