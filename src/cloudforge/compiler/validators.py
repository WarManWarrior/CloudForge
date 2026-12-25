"""Real-binary validators (Hadolint + Kubeconform) for Stage 2 artifacts.

Validation is fail-closed: a missing binary or a timeout returns ``False`` with
a diagnostic message. Callers only invoke these behind ``validate=True`` so
unit tests and the wheel smoke test never require host binaries.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

_SCHEMA_DOWNLOAD_ERROR = "failed downloading schema"
# Seconds to wait before each kubeconform attempt.
_RETRY_DELAYS_SECONDS = (0, 2, 5)
_DEFAULT_TIMEOUT_SECONDS = 180
_CACHE_DIR = Path(
    os.getenv(
        "KUBECONFORM_CACHE_DIR",
        str(Path.home() / ".cache" / "cloudforge" / "kubeconform"),
    )
)


def validate_dockerfile_hadolint(
    dockerfile_text: str, *, timeout: int = _DEFAULT_TIMEOUT_SECONDS
) -> tuple[bool, str]:
    """Validate a Dockerfile using the installed `hadolint` binary."""
    binary = shutil.which("hadolint")
    if binary is None:
        return False, "hadolint not found on PATH; install it or call with validate=False"
    try:
        proc = subprocess.run(
            # Info and style hints vary between Hadolint releases and don't make an
            # image unsafe, so they are reported without failing the run.
            [binary, "--no-color", "--failure-threshold", "warning", "-"],
            input=dockerfile_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"hadolint timed out after {timeout}s"
    output = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, output


def validate_k8s_kubeconform(
    manifests: list[str],
    *,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
    skip_kinds: list[str] | None = None,
) -> tuple[bool, str]:
    """Validate Kubernetes YAML manifests using the installed `kubeconform` binary."""
    binary = shutil.which("kubeconform")
    if binary is None:
        return False, "kubeconform not found on PATH; install it or call with validate=False"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        files: list[str] = []
        for idx, content in enumerate(manifests):
            mf = tmp_path / f"manifest_{idx}.yaml"
            mf.write_text(content, encoding="utf-8")
            files.append(str(mf))

        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        command = [
            binary,
            "-strict",
            "-summary",
            "-cache",
            str(_CACHE_DIR),
        ]
        if skip_kinds:
            command.extend(["-skip", ",".join(skip_kinds)])
        command.extend(files)
        last_error = ""
        for attempt, retry_delay in enumerate(_RETRY_DELAYS_SECONDS):
            time.sleep(retry_delay)
            try:
                proc = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                last_error = f"kubeconform timed out after {timeout}s (attempt {attempt + 1})"
                if attempt >= 1:
                    break
                continue
            output = (proc.stdout + "\n" + proc.stderr).strip()
            # A failed download says nothing about the manifest, so try again. Schemas
            # already fetched stay in the cache. Invalid manifests are never retried.
            if proc.returncode != 0 and _SCHEMA_DOWNLOAD_ERROR in output:
                last_error = output
                continue
            return proc.returncode == 0, output
        return False, last_error
