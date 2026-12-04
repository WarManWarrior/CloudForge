"""Sprint 1 Layer 0 runner with immutable, versioned attempt evidence."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository
from cloudforge.calibration.sprint1_gate import (
    GATE_REPETITIONS,
    compute_corpus_hash,
    evaluate_sprint1_gate,
)
from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    AttemptMetadata,
    GateManifest,
)
from cloudforge.sandbox.profiler import (
    DEFAULT_VUS,
    MAX_CPU_CAP,
    docker_ncpu,
    profile_corpus,
)
from cloudforge.validation.sprint1_report import generate_sprint1_report

HISTORICAL_ATTEMPTS = [
    {
        "attempt": "cycle1-retired-scorer",
        "commit": "cb0d378",
        "rho": "0.5488",
        "p": "0.012224",
        "errors": "0",
        "throttle": "96% on fastapi pbkdf2",
        "verdict": "FAIL",
        "note": "pre-versioning scorer; not reproducible from HEAD",
    },
    {
        "attempt": "holdout-attempt1-28072-errors",
        "commit": "023c1a1",
        "rho": "0.6518",
        "p": "0.001845",
        "errors": "28072",
        "throttle": "n/a",
        "verdict": "PASS (gate ignored errors)",
        "note": "/user-normalize returned 422 on every request; overwritten by 1f36390",
    },
    {
        "attempt": "holdout-attempt2-clean",
        "commit": "1f36390",
        "rho": "0.6888",
        "p": "0.000784",
        "errors": "0",
        "throttle": "n/a",
        "verdict": "PASS",
        "note": "rerun after k6 payload fix",
    },
]


def _text(command: list[str], cwd: Path | None = None) -> str:
    try:
        proc = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return proc.stdout.strip() or "unknown"


def _git_commit(repo_root: Path) -> str:
    return _text(["git", "rev-parse", "HEAD"], cwd=repo_root)


def _git_branch(repo_root: Path) -> str:
    return _text(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)


def _git_dirty(repo_root: Path) -> bool:
    return bool(_text(["git", "status", "--porcelain"], cwd=repo_root).strip())


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _corpus_sources_sha256(corpus_root: Path, k6_script: Path) -> str:
    entries: list[tuple[str, str]] = []
    for app in ("fastapi_app", "express_app"):
        base = corpus_root / app
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in {"__pycache__", "node_modules", ".git"} for part in path.parts):
                continue
            entries.append((path.relative_to(corpus_root).as_posix(), _sha256_file(path)))
    entries.append((k6_script.relative_to(corpus_root).as_posix(), _sha256_file(k6_script)))
    payload = json.dumps(sorted(entries), separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _attempt_directory(repo_root: Path, cycle: int, commit: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    base = repo_root / "artifacts" / "sprint1" / "attempts"
    base.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-2", "-3", "-4"):
        candidate = base / f"{stamp}-cycle{cycle}-{commit[:7]}{suffix}"
        try:
            candidate.mkdir(exist_ok=False)
            return candidate
        except FileExistsError:
            continue
    raise RuntimeError("could not allocate a unique attempt directory")


def _write_latest(
    repo_root: Path,
    cycle: int,
    attempt_id: str,
    gate: object | None = None,
) -> None:
    path = repo_root / "artifacts" / "sprint1" / "LATEST.json"
    data: dict[str, object] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
    data[f"cycle{cycle}"] = attempt_id
    if gate is not None:
        fallback = getattr(gate, "fallback", None)
        data["active"] = {
            "attempt_id": attempt_id,
            "cycle": cycle,
            "valid": getattr(gate, "valid", None),
            "passed": getattr(gate, "passed", None),
            "status": (
                "valid_pass"
                if getattr(gate, "valid", False) and getattr(gate, "passed", False)
                else "valid_fail"
                if getattr(gate, "valid", False)
                else "invalid"
            ),
            "rho_cpu": getattr(gate, "spearman_rho_cpu", None),
            "p_value_cpu": getattr(gate, "p_value_cpu", None),
            "fallback": fallback.model_dump() if fallback is not None else None,
        }
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _write_hashes(attempt_dir: Path) -> None:
    hashes = {
        path.name: _sha256_file(path)
        for path in sorted(attempt_dir.iterdir())
        if path.is_file() and path.name != "hashes.json"
    }
    (attempt_dir / "hashes.json").write_text(
        json.dumps(hashes, indent=2) + "\n", encoding="utf-8"
    )


def _write_attempt_log(repo_root: Path) -> None:
    attempts_root = repo_root / "artifacts" / "sprint1" / "attempts"
    rows: list[list[str]] = []
    for attempt_dir in sorted(attempts_root.iterdir()):
        metadata_path = attempt_dir / "attempt.json"
        gate_path = attempt_dir / "sprint1_gate_result.json"
        if not metadata_path.exists() or not gate_path.exists():
            continue
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
        rows.append(
            [
                metadata["attempt_id"],
                str(metadata["cycle"]),
                metadata["git_commit"][:7],
                metadata["scorer_version"],
                f"{gate['spearman_rho_cpu']:.4f}",
                f"{gate['p_value_cpu']:.6f}",
                "yes" if gate["valid"] else "no",
                "PASS" if gate["passed"] else "FAIL",
                (
                    f"cpu={gate.get('fallback', {}).get('cpu')} "
                    f"mem={gate.get('fallback', {}).get('memory')}"
                ),
                "; ".join(gate.get("failure_reasons", [])) or "-",
            ]
        )
    lines = [
        "# Sprint 1 Attempt Log",
        "",
        "Every gate run is immutable. This file records current attempts and the",
        "historical attempts that were retained for transparency.",
        "",
    ]
    latest_path = repo_root / "artifacts" / "sprint1" / "LATEST.json"
    if latest_path.exists():
        try:
            latest = json.loads(latest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            latest = {}
        active = latest.get("active")
        if isinstance(active, dict):
            lines.extend(
                [
                    f"**Active Cycle {active.get('cycle')} attempt:** "
                    f"`{active.get('attempt_id')}` — status `{active.get('status')}`, "
                    f"fallback CPU=`{active.get('fallback', {}).get('cpu')}` "
                    f"Memory=`{active.get('fallback', {}).get('memory')}`.",
                    "",
                ]
            )
    lines.extend(
        [
            "| Attempt | Cycle | Commit | Scorer | Rho | p(threshold) | Valid | "
            "Verdict | Fallback | Notes |",
            "|---|---:|---|---|---:|---:|---|---|---|---|",
        ]
    )
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    lines.extend(
        [
            "",
            "## Historical attempts (retained, not reused)",
            "",
            "| Attempt | Commit | Rho | p | HTTP errors | Throttle | Verdict | Note |",
            "|---|---|---:|---:|---:|---|---|---|",
        ]
    )
    for item in HISTORICAL_ATTEMPTS:
        lines.append(
            f"| {item['attempt']} | {item['commit']} | {item['rho']} | {item['p']} | "
            f"{item['errors']} | {item['throttle']} | {item['verdict']} | {item['note']} |"
        )
    lines.append("")
    (repo_root / "artifacts" / "sprint1" / "ATTEMPT_LOG.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )


def run_sprint1(
    repo_root: Path,
    *,
    cycle: int = 1,
    repetitions: int = GATE_REPETITIONS,
    cpus: float | None = None,
) -> int:
    """Execute one Cycle (1 or 2) with immutable attempt evidence."""
    if cycle == 1:
        corpus_root = repo_root / "corpus"
        manifest_name = "gate_manifest.json"
        k6_script = corpus_root / "k6" / "probe_route.js"
        image_suffix = "sprint1"
    elif cycle == 2:
        corpus_root = repo_root / "corpus_holdout"
        manifest_name = "holdout_gate_manifest.json"
        k6_script = repo_root / "corpus" / "k6" / "probe_route.js"
        image_suffix = "sprint1-holdout"
    else:
        raise ValueError("cycle must be 1 or 2")

    ncpu = docker_ncpu()
    if ncpu < 4:
        raise SystemExit(
            f"PREFLIGHT FAILED: docker NCPU={ncpu}; at least 4 is required for a finite cap"
        )
    if cpus is None:
        cpus = min(MAX_CPU_CAP, float(ncpu))
    if repetitions < GATE_REPETITIONS:
        raise SystemExit(f"repetitions must be at least {GATE_REPETITIONS}")

    commit = _git_commit(repo_root)
    branch = _git_branch(repo_root)
    dirty = _git_dirty(repo_root)
    attempt_dir = _attempt_directory(repo_root, cycle, commit)
    attempt_id = attempt_dir.name

    manifest = GateManifest.model_validate(
        json.loads((corpus_root / manifest_name).read_text(encoding="utf-8"))
    )
    routes = analyze_repository(corpus_root)
    (attempt_dir / "static_routes.json").write_text(
        json.dumps([route.model_dump(mode="json") for route in routes], indent=2),
        encoding="utf-8",
    )

    measurements = profile_corpus(
        manifest,
        corpus_root,
        attempt_id=attempt_id,
        repetitions=repetitions,
        warmup=1,
        duration_seconds=10,
        vus=DEFAULT_VUS,
        cpus=cpus,
        k6_script=k6_script,
        image_tag_suffix=image_suffix,
        probe_path="/health",
    )
    (attempt_dir / "raw_measurements.jsonl").write_text(
        "\n".join(measurement.model_dump_json() for measurement in measurements) + "\n",
        encoding="utf-8",
    )

    corpus_sources_sha256 = _corpus_sources_sha256(corpus_root, k6_script)
    gate = evaluate_sprint1_gate(
        manifest,
        routes,
        measurements,
        attempt_id=attempt_id,
        git_commit=commit,
        corpus_sources_sha256=corpus_sources_sha256,
        repetitions=repetitions,
    )
    (attempt_dir / "sprint1_gate_result.json").write_text(
        gate.model_dump_json(indent=2), encoding="utf-8"
    )
    (attempt_dir / "sprint1_validation_report.md").write_text(
        generate_sprint1_report(manifest, routes, measurements, gate),
        encoding="utf-8",
    )

    metadata = AttemptMetadata(
        attempt_id=attempt_id,
        cycle=cycle,
        git_commit=commit,
        git_dirty=dirty,
        branch=branch,
        python_version=platform.python_version(),
        host=platform.node(),
        kernel=platform.release(),
        docker_version=_text(["docker", "version", "--format", "{{.Server.Version}}"]),
        k6_version=_text(["k6", "version"]).splitlines()[0],
        analyzer_version=ANALYZER_VERSION,
        scorer_version=SCORER_VERSION,
        manifest_sha256=compute_corpus_hash(manifest),
        corpus_sources_sha256=corpus_sources_sha256,
        k6_script_sha256=_sha256_file(k6_script),
        repetitions=repetitions,
        warmup_repetitions=1,
        vus=DEFAULT_VUS,
        cpu_cap=cpus,
        duration_seconds=10.0,
        image_digests=sorted({measurement.image_digest for measurement in measurements}),
    )
    (attempt_dir / "attempt.json").write_text(
        metadata.model_dump_json(indent=2), encoding="utf-8"
    )
    (attempt_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    _write_hashes(attempt_dir)
    _write_latest(repo_root, cycle, attempt_id, gate)
    _write_attempt_log(repo_root)

    print(
        f"\nCycle {cycle} attempt {attempt_id}: valid={gate.valid} "
        f"rho={gate.spearman_rho_cpu:.4f} p(threshold)={gate.p_value_cpu:.6g} "
        f"passed={gate.passed}"
    )
    if gate.failure_reasons:
        for reason in gate.failure_reasons:
            print(f"  INVALID: {reason}")
    return 0 if gate.valid and gate.passed else 2


def run_sprint1_holdout(
    repo_root: Path,
    *,
    repetitions: int = GATE_REPETITIONS,
    cpus: float | None = None,
) -> int:
    """Execute the Cycle 2 holdout without touching Cycle 1 evidence."""
    return run_sprint1(
        repo_root, cycle=2, repetitions=repetitions, cpus=cpus
    )


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Sprint 1 Layer 0 gate runner")
    parser.add_argument("--holdout", action="store_true", help="run Cycle 2 holdout")
    parser.add_argument("--repetitions", type=int, default=GATE_REPETITIONS)
    parser.add_argument("--cpus", type=float, default=None)
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[3]
    return run_sprint1(
        repo_root,
        cycle=2 if args.holdout else 1,
        repetitions=args.repetitions,
        cpus=args.cpus,
    )


if __name__ == "__main__":
    raise SystemExit(main())
