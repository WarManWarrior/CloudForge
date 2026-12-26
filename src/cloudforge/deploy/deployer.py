"""Deployment and teardown orchestration for BYO-AWS projects.

Dry-run mode is the default. It compiles and validates the Terraform bundle,
estimates cost, and never assumes a role or mutates AWS. Live mode assumes the
customer role, injects only temporary credentials into Terraform/Docker
subprocesses, and records a redacted failure message for the control plane.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cloudforge.deploy.iac_validator import ValidationReport, validate_terraform_bundle
from cloudforge.deploy.terraform_compiler import (
    PreflightSummary,
    TerraformBundle,
    build_preflight_summary,
    compile_terraform_bundle,
)

_DEFAULT_TIMEOUT_SECONDS = 1800
_DEFAULT_COMMAND_TIMEOUT_SECONDS = 900
_ROLLOUT_POLL_SECONDS = 15.0
_ROLLOUT_POLLS = 60
_OUTPUT_KEYS = (
    "public_url",
    "ecr_repository_url",
    "ecs_cluster_name",
    "ecs_service_name",
    "alb_arn_suffix",
    "target_group_arn_suffix",
)
_REQUIRED_OUTPUT_KEYS = (
    "public_url",
    "ecr_repository_url",
    "ecs_cluster_name",
    "ecs_service_name",
)


@dataclass(frozen=True)
class DeploymentRequest:
    deployment_id: str
    project_id: str
    project_name: str
    aws_region: str
    mode: str = "dry_run"
    cpu: int | None = None
    memory: int | None = None
    desired_count: int = 1
    container_port: int = 8000
    health_check_path: str = "/health"
    image_tag: str = "latest"
    environment: str = "prod"
    env_vars: dict[str, str] = field(default_factory=dict)
    role_arn: str | None = None
    external_id: str | None = None
    aws_account_id: str | None = None
    source_dir: Path | None = None
    workspace_dir: Path | None = None
    validate_external: bool = False
    starter_credit_usd: float = 100.0
    generated_dockerfile: str | None = None
    build_strategy: str = "native_template"
    generated_dockerignore: str | None = None
    had_live_resources: bool = False


@dataclass(frozen=True)
class DeploymentResult:
    status: str
    outputs: dict[str, str] = field(default_factory=dict)
    plan_summary: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)
    log: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class _CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def output(self) -> str:
        return (self.stdout + "\n" + self.stderr).strip()


class DeploymentError(RuntimeError):
    """A deployment step failed with a message safe to show to the owner."""


_DENIED_ACTION = re.compile(r"not authorized to perform:\s*([a-zA-Z0-9-]+:[A-Za-z0-9]+)")


def terraform_failure(label: str, output: str) -> str:
    """One plain sentence, a blank line, then Terraform's own errors from the first one."""

    start = output.find("Error:")
    detail = (output[start:] if start >= 0 else output[-3000:]).strip()[:3000]
    denied = list(dict.fromkeys(_DENIED_ACTION.findall(output)))
    if denied:
        summary = (
            f"Your AWS role isn't allowed to do this yet. It is missing {', '.join(denied)}. "
            "Update the role's CloudFormation stack with the current template, then try again."
        )
    else:
        summary = f"{label} failed."
    return f"{summary}\n\n{detail or 'Terraform printed no output.'}"


class DeploymentRunner:
    """Compile, validate, apply, push, and destroy a single deployment."""

    def __init__(
        self,
        *,
        terraform_bin: str | None = None,
        docker_bin: str | None = None,
        aws_bin: str | None = None,
        timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS,
        command_timeout_seconds: int = _DEFAULT_COMMAND_TIMEOUT_SECONDS,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.terraform_bin = terraform_bin
        self.docker_bin = docker_bin
        self.aws_bin = aws_bin
        self.timeout_seconds = timeout_seconds
        self.command_timeout_seconds = command_timeout_seconds
        self._sleep = sleep or time.sleep

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------
    def execute(self, request: DeploymentRequest) -> DeploymentResult:
        """Plan or apply a deployment, then drop Terraform's downloads."""
        try:
            return self._execute(request)
        finally:
            self._drop_downloads(request)

    def destroy(self, request: DeploymentRequest) -> DeploymentResult:
        """Tear down a live deployment with its own Terraform state."""
        try:
            return self._destroy(request)
        finally:
            self._drop_downloads(request)

    def _drop_downloads(self, request: DeploymentRequest) -> None:
        """Delete the provider (about 800 MB) that ``terraform init`` fetched.

        The state is a separate file and stays. Teardown runs init again.
        """
        if request.workspace_dir is not None:
            shutil.rmtree(Path(request.workspace_dir) / ".terraform", ignore_errors=True)

    def _execute(self, request: DeploymentRequest) -> DeploymentResult:
        log: list[str] = []
        try:
            bundle = self._compile(request)
            workspace = self._workspace(request, bundle)
            log.append(f"Compiled {len(bundle.files)} Terraform files in {workspace}.")
            report = self._validate(request, workspace, bundle)
            preflight = build_preflight_summary(
                bundle, starter_credit_usd=request.starter_credit_usd
            )
            plan_summary = self._plan_summary(bundle, preflight, report, request)
            if not report.passed:
                return DeploymentResult(
                    status="failed",
                    plan_summary=plan_summary,
                    validation=report.as_dict(),
                    log=log,
                    error="; ".join(report.errors) or "IaC validation failed",
                )
            if request.mode != "live":
                return DeploymentResult(
                    status="planned",
                    outputs=self._projected_outputs(bundle, request),
                    plan_summary=plan_summary,
                    validation=report.as_dict(),
                    log=log + ["Dry run complete; no AWS role was assumed."],
                )
            return self._execute_live(request, bundle, workspace, plan_summary, log)
        except DeploymentError as exc:
            return DeploymentResult(
                status="failed",
                log=log,
                error=self._redact(str(exc), request),
            )
        except Exception as exc:  # noqa: BLE001 - failures must be user-visible but redacted
            return DeploymentResult(
                status="failed",
                log=log,
                error=self._redact(
                    f"Deployment failed: {type(exc).__name__}", request
                ),
            )

    def _destroy(self, request: DeploymentRequest) -> DeploymentResult:
        log: list[str] = []
        try:
            if request.mode != "live":
                raise DeploymentError("Only live deployments can be destroyed.")
            if not request.role_arn or not request.external_id:
                raise DeploymentError("The deployment has no AWS role to assume.")
            bundle = self._compile(request)
            workspace = self._workspace(request, bundle)
            if not (workspace / "terraform.tfstate").is_file():
                if request.had_live_resources:
                    # Calling this "destroyed" would hide resources that are
                    # still running and still billed.
                    raise DeploymentError(
                        "The Terraform state for this deployment is missing, so CloudForge "
                        f"can't remove its resources. Delete those named "
                        f"'{bundle.name_prefix}' in the AWS console ({request.aws_region})."
                    )
                # Nothing was ever created, so there is nothing to tear down.
                return DeploymentResult(
                    status="destroyed",
                    plan_summary={"mode": request.mode, "terraform_state": "absent"},
                    log=log + ["No Terraform state found; nothing to destroy."],
                )
            credentials = self._assume_role(request)
            env = self._aws_env(request, credentials)
            log.append("Assuming customer role for teardown.")
            if not (workspace / ".terraform").is_dir():
                self._terraform(
                    ["init", "-input=false", "-no-color"],
                    workspace,
                    env,
                    log,
                    "terraform init",
                )
            self._terraform(
                ["destroy", "-auto-approve", "-input=false", "-no-color"],
                workspace,
                env,
                log,
                "terraform destroy",
            )
            return DeploymentResult(
                status="destroyed",
                outputs={},
                plan_summary={"mode": request.mode, "terraform_state": "destroyed"},
                log=log,
            )
        except DeploymentError as exc:
            return DeploymentResult(
                status="failed",
                log=log,
                error=self._redact(str(exc), request),
            )
        except Exception as exc:  # noqa: BLE001 - keep secrets and tracebacks server-side
            return DeploymentResult(
                status="failed",
                log=log,
                error=self._redact(f"Teardown failed: {type(exc).__name__}", request),
            )

    # ------------------------------------------------------------------
    # Compilation and validation
    # ------------------------------------------------------------------
    def _compile(self, request: DeploymentRequest) -> TerraformBundle:
        return compile_terraform_bundle(
            project_name=request.project_name,
            project_id=request.project_id,
            deployment_id=request.deployment_id,
            aws_region=request.aws_region,
            cpu=request.cpu,
            memory=request.memory,
            desired_count=request.desired_count,
            container_port=request.container_port,
            health_check_path=request.health_check_path,
            image_tag=request.image_tag,
            environment=request.environment,
            env_vars=request.env_vars,
        )

    def _workspace(
        self, request: DeploymentRequest, bundle: TerraformBundle
    ) -> Path:
        if request.workspace_dir is not None:
            root = Path(request.workspace_dir)
        else:
            root = Path(tempfile.mkdtemp(prefix=f"cloudforge-deploy-{bundle.name_prefix}-"))
        root.mkdir(parents=True, exist_ok=True)
        for relative, content in bundle.files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return root

    def _validate(
        self,
        request: DeploymentRequest,
        workspace: Path,
        bundle: TerraformBundle,
    ) -> ValidationReport:
        return validate_terraform_bundle(
            bundle.files,
            working_dir=workspace,
            run_external=request.validate_external or request.mode == "live",
            terraform_bin=self.terraform_bin,
            timeout=self.command_timeout_seconds,
        )

    @staticmethod
    def _plan_summary(
        bundle: TerraformBundle,
        preflight: PreflightSummary,
        report: ValidationReport,
        request: DeploymentRequest,
    ) -> dict[str, Any]:
        return {
            "mode": request.mode,
            "name_prefix": bundle.name_prefix,
            "region": bundle.aws_region,
            "cpu": bundle.cpu,
            "memory": bundle.memory,
            "desired_count": bundle.desired_count,
            "estimated_monthly_usd": preflight.estimated_monthly_usd,
            "starter_credit_usd": preflight.starter_credit_usd,
            "remaining_starter_credit_usd": preflight.remaining_starter_credit_usd,
            "within_starter_credits": preflight.within_starter_credits,
            "resources": preflight.resources,
            "data_sources": preflight.data_sources,
            "env_var_keys": sorted(request.env_vars),
            "notes": preflight.notes,
            "validation": report.as_dict(),
        }

    @staticmethod
    def _projected_outputs(
        bundle: TerraformBundle, request: DeploymentRequest
    ) -> dict[str, str]:
        account = request.aws_account_id or "<account-id>"
        outputs = {
            "public_url": "",
            "ecr_repository_url": (
                f"{account}.dkr.ecr.{bundle.aws_region}.amazonaws.com/"
                f"{bundle.name_prefix}"
            ),
            "ecs_cluster_name": bundle.name_prefix,
            "ecs_service_name": bundle.name_prefix,
        }
        return outputs

    # ------------------------------------------------------------------
    # Live execution
    # ------------------------------------------------------------------
    def _execute_live(
        self,
        request: DeploymentRequest,
        bundle: TerraformBundle,
        workspace: Path,
        plan_summary: dict[str, Any],
        log: list[str],
    ) -> DeploymentResult:
        if not request.role_arn or not request.external_id:
            raise DeploymentError("The deployment has no AWS role to assume.")
        if request.source_dir is None or not Path(request.source_dir).is_dir():
            raise DeploymentError("The project workspace is not available for image build.")
        dockerfile = self._resolve_dockerfile(request, workspace)
        credentials = self._assume_role(request)
        env = self._aws_env(request, credentials)
        log.append("Assuming customer role for deployment.")
        self._terraform(
            ["init", "-input=false", "-no-color"],
            workspace,
            env,
            log,
            "terraform init",
        )
        self._terraform(
            ["plan", "-input=false", "-no-color", "-out=terraform.tfplan"],
            workspace,
            env,
            log,
            "terraform plan",
        )
        self._terraform(
            ["apply", "-auto-approve", "-input=false", "-no-color", "terraform.tfplan"],
            workspace,
            env,
            log,
            "terraform apply",
        )
        outputs = self._terraform_outputs(workspace, env, log)
        missing = [key for key in _REQUIRED_OUTPUT_KEYS if not outputs.get(key)]
        if missing:
            raise DeploymentError(
                "Terraform did not return required outputs: " + ", ".join(missing)
            )
        self._push_image(request, outputs["ecr_repository_url"], env, log, dockerfile)
        self._force_new_deployment(request, outputs, env, log)
        self._wait_until_healthy(request, outputs, env, log)
        return DeploymentResult(
            status="live",
            outputs={key: outputs[key] for key in _OUTPUT_KEYS if key in outputs},
            plan_summary=plan_summary,
            validation=plan_summary.get("validation", {}),
            log=log,
        )

    def _assume_role(self, request: DeploymentRequest) -> dict[str, str]:
        try:
            import boto3
            from botocore.exceptions import BotoCoreError, ClientError
        except Exception as exc:  # pragma: no cover - dependency is pinned
            raise DeploymentError("AWS SDK is unavailable.") from exc
        try:
            sts = boto3.client("sts", region_name=request.aws_region)
            assumed = sts.assume_role(
                RoleArn=request.role_arn,
                RoleSessionName=f"cloudforge-deploy-{request.deployment_id[:8]}",
                ExternalId=request.external_id,
            )
            credentials = assumed["Credentials"]
            return {
                "AWS_ACCESS_KEY_ID": credentials["AccessKeyId"],
                "AWS_SECRET_ACCESS_KEY": credentials["SecretAccessKey"],
                "AWS_SESSION_TOKEN": credentials["SessionToken"],
            }
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "AccessDenied")
            raise DeploymentError(f"AWS AssumeRole failed: {code}") from exc
        except BotoCoreError as exc:
            raise DeploymentError(
                f"AWS AssumeRole failed: {type(exc).__name__}"
            ) from exc
        except KeyError as exc:
            raise DeploymentError("AWS AssumeRole returned incomplete credentials.") from exc
        except Exception as exc:  # noqa: BLE001 - never leak boto tracebacks
            raise DeploymentError("AWS AssumeRole failed: unexpected error") from exc

    @staticmethod
    def _aws_env(request: DeploymentRequest, credentials: dict[str, str]) -> dict[str, str]:
        # Do not hand CloudForge secrets (JWT, runner token, Gemini/admission
        # keys) to Terraform/Docker/AWS subprocesses.
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("CLOUDFORGE_")
            and key
            not in {
                "GEMINI_API_KEY",
                "CF_ADMISSION_TOKEN",
                "AWS_PROFILE",
                "AWS_CONFIG_FILE",
                "AWS_SHARED_CREDENTIALS_FILE",
            }
        }
        env.update(credentials)
        env["AWS_DEFAULT_REGION"] = request.aws_region
        env["AWS_REGION"] = request.aws_region
        env["TF_IN_AUTOMATION"] = "1"
        env["CHECKPOINT_DISABLE"] = "1"
        return env

    def _terraform(
        self,
        args: list[str],
        workspace: Path,
        env: dict[str, str],
        log: list[str],
        label: str,
    ) -> _CommandResult:
        binary = self.terraform_bin or _which("terraform") or _which("tofu")
        if not binary:
            raise DeploymentError("terraform/tofu not found on PATH.")
        result = self._run_command(
            [binary, *args],
            cwd=workspace,
            env=env,
            timeout=self.timeout_seconds,
        )
        log.append(f"{label}: exit {result.returncode}")
        if result.returncode != 0:
            raise DeploymentError(
                terraform_failure(label, self._redact(result.output, None))
            )
        return result

    def _terraform_outputs(
        self, workspace: Path, env: dict[str, str], log: list[str]
    ) -> dict[str, str]:
        binary = self.terraform_bin or _which("terraform") or _which("tofu")
        if not binary:
            raise DeploymentError("terraform/tofu not found on PATH.")
        result = self._run_command(
            [binary, "output", "-json", "-no-color"],
            cwd=workspace,
            env=env,
            timeout=self.command_timeout_seconds,
        )
        log.append(f"terraform output: exit {result.returncode}")
        if result.returncode != 0:
            raise DeploymentError(
                "terraform output failed: " + self._redact(result.output, None)[-1200:]
            )
        try:
            raw = json.loads(result.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise DeploymentError("terraform output was not valid JSON.") from exc
        return {
            key: str(value.get("value", "")) if isinstance(value, dict) else str(value)
            for key, value in raw.items()
        }

    def _resolve_dockerfile(
        self, request: DeploymentRequest, workspace_dir: Path | None = None
    ) -> Path:
        """Choose the hardened generated Dockerfile unless BYOD is explicit.

        A repository-controlled Dockerfile bypasses CloudForge's non-root user,
        read-only root filesystem, capability drop, and build-context secret
        policy. It is therefore only used when the project explicitly opted into
        BYOD, and it still passes the hard-block policy first. Generated
        artifacts are written to the deployment workspace, never the cloned
        repository, so the checkout stays clean.
        """

        source_dir = Path(request.source_dir or ".")
        if request.build_strategy == "byod":
            repository_dockerfile = source_dir / "Dockerfile"
            if not repository_dockerfile.is_file():
                raise DeploymentError(
                    "BYOD build requested but the repository has no Dockerfile."
                )
            self._check_repo_dockerfile(repository_dockerfile, source_dir)
            return repository_dockerfile.resolve()
        if request.generated_dockerfile:
            target_root = workspace_dir or request.workspace_dir
            if target_root is None:
                raise DeploymentError("The deployment workspace is not available.")
            target_root = Path(target_root)
            target_root.mkdir(parents=True, exist_ok=True)
            generated = target_root / "Dockerfile.cloudforge"
            exposed = re.findall(
                r"^\s*EXPOSE\s+(\d+)", request.generated_dockerfile, re.MULTILINE
            )
            if exposed and str(request.container_port) not in exposed:
                raise DeploymentError(
                    f"The image listens on port {exposed[-1]}, but this deployment uses "
                    f"port {request.container_port}, so its health checks would fail. "
                    f"Deploy with port {exposed[-1]}, or change the port in the project "
                    "settings and run the pipeline again."
                )
            generated.write_text(request.generated_dockerfile, encoding="utf-8")
            return generated
        raise DeploymentError(
            "No Dockerfile to build: no hardened generated Dockerfile artifact is "
            "available. Run the pipeline first, or opt into BYOD to build the "
            "repository's own Dockerfile."
        )

    @staticmethod
    def _check_repo_dockerfile(dockerfile: Path, context_dir: Path) -> None:
        """Apply the BYOD hard-block policy before a repository Dockerfile builds."""

        from cloudforge.compiler.hadolint_policy import hard_block_reasons

        reasons = hard_block_reasons(
            dockerfile.read_text(encoding="utf-8-sig", errors="ignore"), context_dir
        )
        if reasons:
            raise DeploymentError(
                "BYOD Dockerfile rejected by the build policy: " + "; ".join(reasons)
            )

    def _ecr_login_password(
        self,
        aws: str,
        request: DeploymentRequest,
        env: dict[str, str],
    ) -> _CommandResult:
        """Fetch an ECR auth token, retrying transient failures twice."""

        command = [aws, "ecr", "get-login-password", "--region", request.aws_region]
        last_error = ""
        for attempt in range(3):
            result = self._run_command(
                command,
                cwd=Path(request.source_dir or "."),
                env=env,
                timeout=self.command_timeout_seconds,
            )
            if result.returncode == 0:
                return result
            last_error = self._redact(result.output, request)[-1200:]
            if attempt < 2:
                self._sleep(float(2**attempt))
        raise DeploymentError(
            "ECR login token request failed after 3 attempts: " + last_error
        )

    def _push_image(
        self,
        request: DeploymentRequest,
        repository_url: str,
        env: dict[str, str],
        log: list[str],
        dockerfile: Path,
    ) -> None:
        if request.source_dir is None:
            raise DeploymentError("The project workspace is not available.")
        docker = self.docker_bin or _which("docker")
        aws = self.aws_bin or _which("aws")
        if not docker:
            raise DeploymentError("docker not found on PATH.")
        if not aws:
            raise DeploymentError("aws CLI not found on PATH.")
        registry = repository_url.split("/", 1)[0]
        login = self._ecr_login_password(aws, request, env)
        auth = self._run_command(
            [docker, "login", "--username", "AWS", "--password-stdin", registry],
            cwd=Path(request.source_dir),
            env=env,
            timeout=self.command_timeout_seconds,
            input_text=login.stdout.strip(),
        )
        log.append(f"ecr login: exit {auth.returncode}")
        if auth.returncode != 0:
            raise DeploymentError(
                "ECR login failed: " + self._redact(auth.output, request)[-1200:]
            )
        image = f"{repository_url}:{request.image_tag}"
        with self._build_ignore_rules(request):
            build = self._run_command(
                [
                    docker,
                    "build",
                    "--platform",
                    "linux/amd64",
                    "-f",
                    str(dockerfile),
                    "-t",
                    image,
                    str(request.source_dir),
                ],
                cwd=Path(request.source_dir),
                env=env,
                timeout=self.timeout_seconds,
            )
        log.append(f"docker build: exit {build.returncode}")
        if build.returncode != 0:
            raise DeploymentError(
                "Docker build failed: " + self._redact(build.output, request)[-1200:]
            )
        push = self._run_command(
            [docker, "push", image],
            cwd=Path(request.source_dir),
            env=env,
            timeout=self.timeout_seconds,
        )
        log.append(f"docker push: exit {push.returncode}")
        if push.returncode != 0:
            raise DeploymentError(
                "Docker push failed: " + self._redact(push.output, request)[-1200:]
            )

    @staticmethod
    @contextmanager
    def _build_ignore_rules(request: DeploymentRequest) -> Iterator[None]:
        """Put the generated .dockerignore in the build context while it builds.

        Docker's legacy builder only reads the file at the root of the context.
        Without it, .git history and .env files would be copied into the image.
        """

        if request.build_strategy == "byod" or not request.generated_dockerignore:
            yield
            return
        target = Path(request.source_dir or ".") / ".dockerignore"
        if target.is_symlink():
            raise DeploymentError("The repository's .dockerignore must be a regular file.")
        original = target.read_bytes() if target.is_file() else None
        try:
            target.write_text(request.generated_dockerignore, encoding="utf-8")
            yield
        finally:
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(original)

    def _force_new_deployment(
        self,
        request: DeploymentRequest,
        outputs: dict[str, str],
        env: dict[str, str],
        log: list[str],
    ) -> None:
        aws = self.aws_bin or _which("aws")
        if not aws:
            raise DeploymentError("aws CLI not found on PATH.")
        result = self._run_command(
            [
                aws,
                "ecs",
                "update-service",
                "--cluster",
                outputs["ecs_cluster_name"],
                "--service",
                outputs["ecs_service_name"],
                "--force-new-deployment",
                "--region",
                request.aws_region,
            ],
            cwd=Path(request.source_dir or "."),
            env=env,
            timeout=self.command_timeout_seconds,
        )
        log.append(f"ecs update-service: exit {result.returncode}")
        if result.returncode != 0:
            raise DeploymentError(
                "ECS force deployment failed: "
                + self._redact(result.output, request)[-1200:]
            )

    def _wait_until_healthy(
        self,
        request: DeploymentRequest,
        outputs: dict[str, str],
        env: dict[str, str],
        log: list[str],
    ) -> None:
        """Wait for ECS to finish the rollout before calling the app live."""

        aws = self.aws_bin or _which("aws")
        if not aws:
            raise DeploymentError("aws CLI not found on PATH.")
        command = [
            aws,
            "ecs",
            "describe-services",
            "--cluster",
            outputs["ecs_cluster_name"],
            "--services",
            outputs["ecs_service_name"],
            "--region",
            request.aws_region,
            "--output",
            "json",
        ]
        events: list[str] = []
        read_error = ""
        for attempt in range(_ROLLOUT_POLLS):
            if attempt:
                self._sleep(_ROLLOUT_POLL_SECONDS)
            result = self._run_command(
                command,
                cwd=Path(request.source_dir or "."),
                env=env,
                timeout=self.command_timeout_seconds,
            )
            try:
                service = json.loads(result.stdout or "{}")["services"][0]
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                read_error = self._redact(result.output, request)[-400:]
                continue
            read_error = ""
            events = [str(item.get("message", "")) for item in service.get("events", [])[:3]]
            primary = next(
                (
                    item
                    for item in service.get("deployments", [])
                    if item.get("status") == "PRIMARY"
                ),
                {},
            )
            state = primary.get("rolloutState")
            if state == "COMPLETED":
                log.append("ecs rollout: healthy")
                return
            if state == "FAILED":
                events.insert(0, str(primary.get("rolloutStateReason", "")))
                break
        log.append("ecs rollout: not healthy")
        reason = " ".join(item for item in events if item) or read_error or "no events reported"
        raise DeploymentError(
            "The AWS resources were created, but the app didn't become healthy. ECS says: "
            + self._redact(reason, request)[:900]
            + f" Check the CloudWatch log group /ecs/{outputs['ecs_service_name']}, then fix "
            "the app and deploy again. Tear this deployment down to stop its charges."
        )

    # ------------------------------------------------------------------
    # Process and secret hygiene
    # ------------------------------------------------------------------
    def _run_command(
        self,
        command: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        timeout: int,
        input_text: str | None = None,
    ) -> _CommandResult:
        try:
            proc = subprocess.run(
                command,
                cwd=str(cwd),
                env=env,
                input=input_text,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError:
            return _CommandResult(127, "", f"{command[0]} not found")
        except subprocess.TimeoutExpired:
            return _CommandResult(124, "", f"{command[0]} timed out")
        except OSError as exc:
            return _CommandResult(126, "", f"{command[0]} failed: {type(exc).__name__}")
        return _CommandResult(proc.returncode, proc.stdout or "", proc.stderr or "")

    @staticmethod
    def _redact(text: str, request: DeploymentRequest | None) -> str:
        redacted = _HARDCODED_KEY_RE.sub("***REDACTED***", text)
        if request is not None:
            for value in (request.role_arn, request.external_id):
                if value and len(value) >= 8:
                    redacted = redacted.replace(value, "***REDACTED***")
        redacted = re.sub(
            r"(?i)(aws_secret_access_key|aws_session_token|password)\s*[=:]\s*\S+",
            r"\1=***REDACTED***",
            redacted,
        )
        return redacted[:4000]


_HARDCODED_KEY_RE = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")


def _which(name: str) -> str | None:
    return shutil.which(name)


__all__ = [
    "DeploymentError",
    "DeploymentRequest",
    "DeploymentResult",
    "DeploymentRunner",
]
