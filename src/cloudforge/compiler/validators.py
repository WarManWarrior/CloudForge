"""Real-binary validators (Hadolint + Kubeconform) for Stage 2 artifacts."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path


def validate_dockerfile_hadolint(dockerfile_text: str) -> tuple[bool, str]:
    """Validate a Dockerfile using the installed `hadolint` binary."""
    proc = subprocess.run(
        ["hadolint", "-"],
        input=dockerfile_text,
        capture_output=True,
        text=True,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, output


def validate_k8s_kubeconform(manifests: list[str]) -> tuple[bool, str]:
    """Validate Kubernetes YAML manifests using the installed `kubeconform` binary."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        files: list[str] = []
        for idx, content in enumerate(manifests):
            mf = tmp_path / f"manifest_{idx}.yaml"
            mf.write_text(content, encoding="utf-8")
            files.append(str(mf))

        proc = subprocess.run(
            ["kubeconform", "-strict", "-summary", *files],
            capture_output=True,
            text=True,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, output
