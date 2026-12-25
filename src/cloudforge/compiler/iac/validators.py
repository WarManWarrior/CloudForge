"""Static Terraform/Helm validators with graceful unavailable status."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from cloudforge.compiler.iac.models import ValidationResult
from cloudforge.compiler.validators import validate_k8s_kubeconform

_DEFAULT_TIMEOUT = 180
_KUBECONFORM_SKIP = ["ExternalSecret", "ClusterSecretStore"]


def _run(
    command: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = _DEFAULT_TIMEOUT,
    env: dict[str, str] | None = None,
):
    return subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=env,
    )


def _write_tree(files: dict[str, str], root: Path) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _binary(name: str) -> str | None:
    if name == "terraform":
        configured = os.getenv("CLOUDFORGE_TERRAFORM_BIN", "").strip()
        if configured:
            return shutil.which(configured) or configured
        return shutil.which("terraform") or shutil.which("tofu")
    return shutil.which(name)


def _missing(name: str) -> ValidationResult:
    return ValidationResult(status="unavailable", output=f"{name} not found on PATH")


def validate_terraform_fmt(files: dict[str, str], terraform_bin: str | None = None) -> ValidationResult:
    binary = terraform_bin or _binary("terraform")
    if not binary:
        return _missing("terraform")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        proc = _run([binary, "fmt", "-check", "-recursive", str(root / "infra")])
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return ValidationResult(
            status="passed" if proc.returncode == 0 else "failed", output=output
        )


def validate_terraform_validate(
    files: dict[str, str], terraform_bin: str | None = None
) -> ValidationResult:
    binary = terraform_bin or _binary("terraform")
    if not binary:
        return _missing("terraform")
    outputs: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        candidates = sorted(
            {
                path.parent
                for path in (root / "infra").rglob("*.tf")
                if any(part in {"modules", "environments"} for part in path.parts)
            }
        )
        cache_dir = root / ".terraform-plugin-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["TF_PLUGIN_CACHE_DIR"] = str(cache_dir)
        env["TF_IN_AUTOMATION"] = "1"
        env["CHECKPOINT_DISABLE"] = "1"
        for directory in candidates:
            if not any(directory.glob("*.tf")):
                continue
            if (directory / "backend.tf").exists() and not any(
                line.strip().startswith("terraform {")
                for line in (directory / "backend.tf").read_text(encoding="utf-8").splitlines()
            ):
                # Commented backend placeholder: init must still be backend-free.
                pass
            init = _run(
                [binary, "init", "-backend=false", "-input=false"],
                cwd=directory,
                env=env,
            )
            outputs.append(f"{directory.name} init:\n{init.stdout}{init.stderr}")
            if init.returncode != 0:
                return ValidationResult(status="failed", output="\n".join(outputs))
            validate = _run(
                [binary, "validate", "-no-color"], cwd=directory, env=env
            )
            outputs.append(f"{directory.name} validate:\n{validate.stdout}{validate.stderr}")
            if validate.returncode != 0:
                return ValidationResult(status="failed", output="\n".join(outputs))
            # Free per-environment provider links before initializing the next
            # environment; the plugin cache keeps the downloaded providers.
            shutil.rmtree(directory / ".terraform", ignore_errors=True)
    return ValidationResult(status="passed", output="\n".join(outputs)[:4000])


def validate_tflint(files: dict[str, str]) -> ValidationResult:
    binary = _binary("tflint")
    if not binary:
        return _missing("tflint")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        infra = root / "infra"
        init = _run([binary, "--init", "--chdir", str(infra)], cwd=infra)
        outputs = [f"init:\n{init.stdout}{init.stderr}"]
        if init.returncode != 0:
            return ValidationResult(status="failed", output="\n".join(outputs))
        candidates = sorted({path.parent for path in infra.rglob("*.tf")})
        for directory in candidates:
            proc = _run([binary, "--chdir", str(directory)], cwd=directory)
            outputs.append(f"{directory.name}:\n{proc.stdout}{proc.stderr}")
            if proc.returncode != 0:
                return ValidationResult(status="failed", output="\n".join(outputs))
    return ValidationResult(status="passed", output="\n".join(outputs)[:4000])


def validate_checkov(files: dict[str, str]) -> ValidationResult:
    binary = _binary("checkov")
    if not binary:
        return _missing("checkov")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        command = [
            binary,
            "-d",
            str(root / "infra"),
            "--framework",
            "terraform",
            "--compact",
            "--quiet",
        ]
        config_file = root / "infra" / "checkov.yaml"
        if config_file.is_file():
            command.extend(["--config-file", str(config_file)])
        proc = _run(command)
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return ValidationResult(
            status="passed" if proc.returncode == 0 else "failed", output=output
        )


def _chart_dirs(files: dict[str, str], root: Path) -> list[Path]:
    return sorted({path.parent for path in root.rglob("Chart.yaml")})


def validate_helm_lint(files: dict[str, str]) -> ValidationResult:
    binary = _binary("helm")
    if not binary:
        return _missing("helm")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        outputs: list[str] = []
        for chart in _chart_dirs(files, root):
            values = chart / "values-dev.yaml"
            command = [binary, "lint", str(chart)]
            if values.is_file():
                command.extend(["-f", str(values)])
            proc = _run(command)
            outputs.append(f"{chart.name}:\n{proc.stdout}{proc.stderr}")
            if proc.returncode != 0:
                return ValidationResult(status="failed", output="\n".join(outputs))
    return ValidationResult(status="passed", output="\n".join(outputs)[:4000])


def validate_helm_kubeconform(files: dict[str, str]) -> ValidationResult:
    helm = _binary("helm")
    if not helm:
        return _missing("helm")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_tree(files, root)
        outputs: list[str] = []
        for chart in _chart_dirs(files, root):
            values = chart / "values-prod.yaml"
            command = [helm, "template", str(chart)]
            if values.is_file():
                command.extend(["-f", str(values)])
            proc = _run(command, timeout=120)
            outputs.append(f"{chart.name} template rc={proc.returncode}")
            if proc.returncode != 0:
                return ValidationResult(
                    status="failed", output="\n".join(outputs) + "\n" + proc.stderr
                )
            ok, out = validate_k8s_kubeconform(
                [proc.stdout], skip_kinds=_KUBECONFORM_SKIP
            )
            outputs.append(out)
            if not ok:
                return ValidationResult(status="failed", output="\n".join(outputs))
    return ValidationResult(status="passed", output="\n".join(outputs)[:4000])


def validate_iac_bundle(
    terraform_files: dict[str, str],
    helm_files: dict[str, str],
    terraform_bin: str | None = None,
) -> dict[str, ValidationResult]:
    return {
        "terraform_fmt": validate_terraform_fmt(terraform_files, terraform_bin),
        "terraform_validate": validate_terraform_validate(terraform_files, terraform_bin),
        "tflint": validate_tflint(terraform_files),
        "checkov": validate_checkov(terraform_files),
        "helm_lint": validate_helm_lint(helm_files),
        "kubeconform": validate_helm_kubeconform(helm_files),
    }


__all__ = [
    "validate_checkov",
    "validate_helm_kubeconform",
    "validate_helm_lint",
    "validate_iac_bundle",
    "validate_terraform_fmt",
    "validate_terraform_validate",
    "validate_tflint",
]
