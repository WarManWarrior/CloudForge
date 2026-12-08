"""Deterministic Terraform validation for BYO-AWS deployment bundles.

External tools (Terraform/OpenTofu, tflint, Checkov) are optional at the
package level and are reported as ``unavailable``/``skipped`` when absent.
A built-in structural policy check always runs, so a failed provider
constraint, hardcoded key, internet-exposed SSH port, or non-CloudForge name
can never be masked by a missing external binary.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from cloudforge.deploy.terraform_compiler import AWS_PROVIDER_CONSTRAINT

_DEFAULT_TIMEOUT_SECONDS = 180
_HARDCODED_KEY_RE = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_STATIC_KEY_ASSIGNMENT_RE = re.compile(
    r"(?i)\baws_(?:access_key_id|secret_access_key)\s*=\s*\"[^\"]{12,}\""
)
_TOP_LEVEL_NAME_RE = re.compile(r"^(name|name_prefix|family|bucket)\s*=\s*(.+?)\s*$")
_BLOCK_OPEN_RE = re.compile(
    r'^\s*(resource|data)\s+"([^"]+)"\s+"([^"]+)"\s*\{', re.MULTILINE
)
_SSH_PORT_RE = re.compile(r"\b(?:from_port|to_port|port)\s*=\s*22\b")
_PUBLIC_CIDR_RE = re.compile(
    r'"(?:0\.0\.0\.0/0|::/0)"|cidr_ipv4\s*=\s*"0\.0\.0\.0/0"'
)


@dataclass(frozen=True)
class ValidationCheck:
    status: Literal["passed", "failed", "skipped", "unavailable"]
    output: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"status": self.status, "output": self.output[:4000]}


@dataclass(frozen=True)
class ValidationReport:
    status: Literal["passed", "failed"]
    structural: dict[str, bool]
    checks: dict[str, ValidationCheck] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    @property
    def terraform_available(self) -> bool:
        return self.checks.get("terraform_init", ValidationCheck("unavailable")).status != (
            "unavailable"
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "structural": dict(self.structural),
            "checks": {name: check.as_dict() for name, check in self.checks.items()},
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class _CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def output(self) -> str:
        return (self.stdout + "\n" + self.stderr).strip()


def _binary(name: str, override: str | None = None) -> str | None:
    if override:
        return shutil.which(override) or override
    env_name = {
        "terraform": "CLOUDFORGE_TERRAFORM_BIN",
        "tflint": "CLOUDFORGE_TFLINT_BIN",
        "checkov": "CLOUDFORGE_CHECKOV_BIN",
    }.get(name)
    configured = (os.getenv(env_name, "") if env_name else "").strip()
    if configured:
        return shutil.which(configured) or configured
    if name == "terraform":
        return shutil.which("terraform") or shutil.which("tofu")
    return shutil.which(name)


def _run(
    command: list[str],
    *,
    cwd: Path,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
) -> _CommandResult:
    env = dict(os.environ)
    env["TF_IN_AUTOMATION"] = "1"
    env["CHECKPOINT_DISABLE"] = "1"
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=env,
        )
    except FileNotFoundError:
        return _CommandResult(127, "", f"{command[0]} not found")
    except subprocess.TimeoutExpired:
        return _CommandResult(124, "", f"{command[0]} timed out")
    except OSError as exc:
        return _CommandResult(126, "", f"{command[0]} failed: {type(exc).__name__}")
    return _CommandResult(proc.returncode, proc.stdout or "", proc.stderr or "")


def _write_tree(files: dict[str, str], root: Path) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _resource_blocks(files: dict[str, str]):
    """Yield (type, name, body) for every resource/data block.

    The generated HCL is simple, but brace counting tracks quoted strings so a
    ``{`` inside ``jsonencode`` cannot terminate a block early.
    """
    for content in files.values():
        for match in _BLOCK_OPEN_RE.finditer(content):
            kind, block_type, name = match.groups()
            start = match.end()
            depth = 1
            index = start
            in_string = False
            escaped = False
            while index < len(content) and depth:
                char = content[index]
                if in_string:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        in_string = False
                elif char == '"':
                    in_string = True
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                index += 1
            body = content[start : index - 1]
            yield f"{kind}:{block_type}", name, body


def _aws_provider_constraint_present(files: dict[str, str]) -> bool:
    combined = "\n".join(files.values())
    source = r'source\s*=\s*"hashicorp/aws"'
    accepted = (
        r'version\s*=\s*"~>\s*6(?:\.\d+)?"',
        r'version\s*=\s*"==\s*6(?:\.\d+)?"',
        r'version\s*=\s*">=\s*6[^"]*<\s*7[^"]*"',
    )
    for pattern in accepted:
        if re.search(source + r"[\s\S]{0,240}?" + pattern, combined):
            return True
        if re.search(pattern + r"[\s\S]{0,240}?" + source, combined):
            return True
    return False


def _hardcoded_credentials_present(files: dict[str, str]) -> bool:
    combined = "\n".join(files.values())
    return bool(
        _HARDCODED_KEY_RE.search(combined)
        or _STATIC_KEY_ASSIGNMENT_RE.search(combined)
    )


def _ssh_open_to_world(files: dict[str, str]) -> bool:
    for block_kind, _name, body in _resource_blocks(files):
        if block_kind not in {
            "resource:aws_security_group",
            "resource:aws_security_group_rule",
            "resource:aws_vpc_security_group_ingress_rule",
        }:
            continue
        if _SSH_PORT_RE.search(body) and _PUBLIC_CIDR_RE.search(body):
            return True
    return False


def _name_has_prefix(value: str) -> bool:
    literal = value.strip().rstrip(",")
    if literal.startswith(("local.name", "var.name_prefix", "${local.name", "${var.name_prefix")):
        return True
    if literal.startswith('"'):
        inner = literal.strip('"')
        if inner.startswith(
            ("cloudforge-", "/cloudforge-", "/ecs/cloudforge-", "/aws/cloudforge-")
        ):
            return True
        if "${local.name" in inner or "${var.name_prefix" in inner:
            return True
        if inner.startswith("${aws_"):
            # A dynamic reference is not a literal name; the referenced
            # resource is checked on its own definition.
            return True
        return False
    return True


def _top_level_name_assignments(body: str):
    """Yield name assignments that belong to the resource itself, not nested blocks."""
    depth = 0
    for line in body.splitlines():
        stripped = line.strip()
        if depth == 0:
            match = _TOP_LEVEL_NAME_RE.match(stripped)
            if match:
                yield match.group(1), match.group(2)
        depth += line.count("{") - line.count("}")
        if depth < 0:
            depth = 0


def _bad_resource_names(files: dict[str, str]) -> list[str]:
    bad: list[str] = []
    for block_kind, _name, body in _resource_blocks(files):
        if block_kind.startswith("data:"):
            continue
        for key, value in _top_level_name_assignments(body):
            if not _name_has_prefix(value):
                bad.append(f"{key} = {value.strip()}")
    return bad


def _required_tags_present(files: dict[str, str]) -> bool:
    combined = "\n".join(files.values())
    return all(
        token in combined
        for token in ("ManagedBy", "ProjectId", "DeploymentId", "CloudForge")
    )


def run_structural_checks(files: dict[str, str]) -> tuple[dict[str, bool], list[str]]:
    """Run the always-on policy gate against the generated HCL."""
    tf_files = {name: text for name, text in files.items() if name.endswith(".tf")}
    structural = {
        "terraform_present": bool(tf_files),
        "aws_provider_constraint": _aws_provider_constraint_present(tf_files),
        "no_hardcoded_credentials": not _hardcoded_credentials_present(tf_files),
        "no_public_ssh": not _ssh_open_to_world(tf_files),
        "cloudforge_naming_prefix": not _bad_resource_names(tf_files),
        "required_tags": _required_tags_present(tf_files),
    }
    errors: list[str] = []
    messages = {
        "terraform_present": "No Terraform files were provided.",
        "aws_provider_constraint": (
            f"Terraform must pin hashicorp/aws {AWS_PROVIDER_CONSTRAINT}."
        ),
        "no_hardcoded_credentials": (
            "Hardcoded AWS access keys are not permitted in generated Terraform."
        ),
        "no_public_ssh": "Port 22 must not be exposed to 0.0.0.0/0 or ::/0.",
        "cloudforge_naming_prefix": (
            "Every literal resource name must start with 'cloudforge-'."
        ),
        "required_tags": (
            "Resources must carry ManagedBy, ProjectId, and DeploymentId tags."
        ),
    }
    for name, passed in structural.items():
        if not passed:
            errors.append(messages[name])
    bad_names = _bad_resource_names(tf_files)
    if bad_names:
        errors.extend(f"Non-compliant name: {item}" for item in bad_names[:5])
    return structural, errors


def _terraform_checks(
    root: Path,
    *,
    terraform_bin: str | None,
    timeout: int,
) -> dict[str, ValidationCheck]:
    binary = _binary("terraform", terraform_bin)
    if not binary:
        return {
            "terraform_init": ValidationCheck(
                "unavailable", "terraform/tofu not found on PATH"
            ),
            "terraform_validate": ValidationCheck(
                "unavailable", "terraform/tofu not found on PATH"
            ),
        }
    init = _run(
        [binary, "init", "-backend=false", "-input=false", "-no-color"],
        cwd=root,
        timeout=timeout,
    )
    checks = {"terraform_init": ValidationCheck(_status(init), init.output[:4000])}
    if init.returncode != 0:
        checks["terraform_validate"] = ValidationCheck(
            "skipped", "terraform init failed; validate not run"
        )
        return checks
    validate = _run([binary, "validate", "-no-color"], cwd=root, timeout=timeout)
    checks["terraform_validate"] = ValidationCheck(
        _status(validate), validate.output[:4000]
    )
    return checks


def _tflint_check(root: Path, *, timeout: int) -> ValidationCheck:
    binary = _binary("tflint")
    if not binary:
        return ValidationCheck("skipped", "tflint not found on PATH")
    init = _run([binary, "--init"], cwd=root, timeout=timeout)
    if init.returncode != 0:
        return ValidationCheck("failed", init.output[:4000])
    proc = _run([binary, "--format", "compact"], cwd=root, timeout=timeout)
    return ValidationCheck(_status(proc), proc.output[:4000])


def _checkov_check(root: Path, *, timeout: int) -> ValidationCheck:
    binary = _binary("checkov")
    if not binary:
        return ValidationCheck("skipped", "checkov not found on PATH")
    proc = _run(
        [
            binary,
            "-d",
            str(root),
            "--framework",
            "terraform",
            "-o",
            "json",
            "--quiet",
            "--compact",
        ],
        cwd=root,
        timeout=timeout,
    )
    return ValidationCheck(_status(proc), proc.output[:4000])


def _status(result: _CommandResult) -> Literal["passed", "failed"]:
    return "passed" if result.returncode == 0 else "failed"


def validate_terraform_bundle(
    files: dict[str, str],
    *,
    working_dir: Path | str | None = None,
    run_external: bool = True,
    terraform_bin: str | None = None,
    run_tflint: bool = True,
    run_checkov: bool = True,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
) -> ValidationReport:
    """Validate a Terraform bundle, returning a structured report.

    The structural gate always runs. External tools run only when
    ``run_external`` is true and the binaries are available. Missing optional
    tools are reported honestly rather than treated as a pass.
    """
    structural, errors = run_structural_checks(files)
    checks: dict[str, ValidationCheck] = {}

    if run_external:
        with tempfile.TemporaryDirectory(prefix="cloudforge-tf-") as tmp:
            root = Path(working_dir) if working_dir is not None else Path(tmp)
            root.mkdir(parents=True, exist_ok=True)
            _write_tree(files, root)
            checks.update(
                _terraform_checks(root, terraform_bin=terraform_bin, timeout=timeout)
            )
            if run_tflint:
                checks["tflint"] = _tflint_check(root, timeout=timeout)
            if run_checkov:
                checks["checkov"] = _checkov_check(root, timeout=timeout)
    else:
        checks["terraform_init"] = ValidationCheck(
            "skipped", "external validation disabled"
        )
        checks["terraform_validate"] = ValidationCheck(
            "skipped", "external validation disabled"
        )

    failed_external = [
        name for name, check in checks.items() if check.status == "failed"
    ]
    for name in failed_external:
        errors.append(f"External validation check failed: {name}")
    if (
        run_external
        and checks.get("terraform_init", ValidationCheck("skipped")).status
        == "unavailable"
    ):
        errors.append("Terraform/OpenTofu is unavailable; the validation gate cannot pass.")

    report_status: Literal["passed", "failed"] = (
        "failed" if errors or failed_external else "passed"
    )
    return ValidationReport(
        status=report_status,
        structural=structural,
        checks=checks,
        errors=errors,
    )


__all__ = [
    "ValidationCheck",
    "ValidationReport",
    "run_structural_checks",
    "validate_terraform_bundle",
]
