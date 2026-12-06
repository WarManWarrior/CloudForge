"""Artifact emission helpers with build-context secret-safety enforcement."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

from cloudforge.contracts.models import CompiledArtifacts, Phase1Artifacts

_REQUIRED_IGNORES = (".env", ".env.*", ".envrc", ".git")


def parse_dockerignore(text: str) -> list[str]:
    """Return normalized non-comment patterns from a .dockerignore body."""
    patterns: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            continue
        patterns.append(line.lstrip("/"))
    return patterns


def _pattern_matches(path: str, pattern: str) -> bool:
    if pattern in {".env.*", ".env*"} and path.startswith(".env."):
        return True
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path, pattern.rstrip("/"))


def dockerignore_covers(
    patterns: list[str], required: tuple[str, ...] = _REQUIRED_IGNORES
) -> bool:
    """Return True when every required path is matched by a pattern."""
    return all(any(_pattern_matches(item, pattern) for pattern in patterns) for item in required)


def ensure_build_context(context_dir: Path) -> list[str]:
    """Fail closed when a build context could bake secrets or Git metadata in.

    The context must contain a ``.dockerignore`` whose patterns cover ``.env``,
    ``.env.*``, ``.envrc``, and ``.git``. A real ``.env`` file in the context is
    rejected unless the ignore file covers it.
    """
    context_dir = Path(context_dir)
    if not context_dir.is_dir():
        raise ValueError(f"Build context is not a directory: {context_dir}")
    ignore_path = context_dir / ".dockerignore"
    if not ignore_path.is_file():
        raise ValueError(
            f"Refusing to build {context_dir}: missing .dockerignore that excludes secrets"
        )
    patterns = parse_dockerignore(ignore_path.read_text(encoding="utf-8"))
    if not dockerignore_covers(patterns):
        missing = [
            item
            for item in _REQUIRED_IGNORES
            if not any(_pattern_matches(item, pattern) for pattern in patterns)
        ]
        raise ValueError(
            f"Refusing to build {context_dir}: .dockerignore must exclude secrets "
            f"and Git metadata; missing coverage for {sorted(set(missing))}"
        )
    return patterns


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_artifact_bundle(output_dir: Path, files: dict[str, str]) -> list[Path]:
    """Atomically write a named artifact bundle; reject unsafe relative names."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, content in files.items():
        target = (output_dir / name).resolve()
        if output_dir.resolve() not in target.parents:
            raise ValueError(f"Artifact name escapes output directory: {name!r}")
        _atomic_write(target, content)
        written.append(target)
    return written


def _dockerignore_from_phase1(phase1: Phase1Artifacts) -> str:
    if not phase1.dockerignore:
        raise ValueError("Phase 1 artifacts are missing a generated .dockerignore")
    return phase1.dockerignore


def write_phase1_context(context_dir: Path, phase1: Phase1Artifacts) -> list[Path]:
    """Write Dockerfile + .dockerignore into a build context and verify coverage."""
    written = write_artifact_bundle(
        context_dir,
        {
            "Dockerfile": phase1.dockerfile,
            ".dockerignore": _dockerignore_from_phase1(phase1),
        },
    )
    ensure_build_context(Path(context_dir))
    return written


def write_compiled_bundle(output_dir: Path, artifacts: CompiledArtifacts) -> list[Path]:
    """Write the complete Stage 2 bundle and verify build-context coverage."""
    files = {
        "Dockerfile": artifacts.dockerfile,
        ".dockerignore": artifacts.dockerignore,
        "ci.yml": artifacts.ci_workflow,
        "deployment.yaml": artifacts.k8s_deployment,
        "service.yaml": artifacts.k8s_service,
    }
    if artifacts.k8s_configmap:
        files["configmap.yaml"] = artifacts.k8s_configmap
    if artifacts.k8s_secret:
        files["secret.yaml"] = artifacts.k8s_secret
    if artifacts.k8s_networkpolicy:
        files["networkpolicy.yaml"] = artifacts.k8s_networkpolicy
    if artifacts.controller_config:
        files["controller-config.env"] = artifacts.controller_config
    written = write_artifact_bundle(output_dir, files)
    ensure_build_context(Path(output_dir))
    return written


__all__ = [
    "dockerignore_covers",
    "ensure_build_context",
    "parse_dockerignore",
    "write_artifact_bundle",
    "write_compiled_bundle",
    "write_phase1_context",
]
