"""Deterministic Terraform compilation for a single BYO-AWS Fargate service.

The compiler is intentionally pure: the same project name, project id,
deployment id, region, and resource inputs always produce byte-identical HCL.
No timestamps, host paths, account ids, or random values are embedded in the
generated files. The caller writes the returned mapping to a temporary
workspace before running Terraform.
"""

from __future__ import annotations

import hashlib
import json
import re
import textwrap
from dataclasses import dataclass, field
from typing import Any

AWS_PROVIDER_CONSTRAINT = "~> 6.0"
MANAGED_BY_TAG = "CloudForge"
_NAME_PREFIX = "cloudforge-"
_SLUG_MAX_LENGTH = 10
_SHORT_ID_LENGTH = 8

# Fargate task CPU/memory combinations accepted by the ECS API.
FARGATE_MEMORY_MIB: dict[int, tuple[int, ...]] = {
    256: (512, 1024, 2048),
    512: (1024, 2048, 3072, 4096),
    1024: (2048, 3072, 4096, 5120, 6144, 7168, 8192),
    2048: (
        4096,
        5120,
        6144,
        7168,
        8192,
        9216,
        10240,
        11264,
        12288,
        13312,
        14336,
        15360,
        16384,
    ),
    4096: (
        8192,
        9216,
        10240,
        11264,
        12288,
        13312,
        14336,
        15360,
        16384,
        17408,
        18432,
        19456,
        20480,
        21504,
        22528,
        23552,
        24576,
        25600,
        26624,
        27648,
        28672,
        29696,
        30720,
    ),
    8192: (
        16384,
        20480,
        24576,
        28672,
        32768,
        36864,
        40960,
        45056,
        49152,
        53248,
        57344,
        61440,
    ),
    16384: (
        32768,
        40960,
        49152,
        57344,
        65536,
        73728,
        81920,
        90112,
        98304,
        106496,
        114688,
        122880,
    ),
}

_DEFAULT_CPU = 256
_DEFAULT_MEMORY = 512
_DEFAULT_CONTAINER_PORT = 8000
_DEFAULT_HEALTH_PATH = "/health"
_DEFAULT_LOG_RETENTION = 365
_DEFAULT_IMAGE_TAG = "latest"

# Public on-demand us-east-1 list prices used for a deterministic estimate.
_FARGATE_VCPU_HOUR_USD = 0.04048
_FARGATE_GB_HOUR_USD = 0.004445
_ALB_HOUR_USD = 0.0225
_ALB_LCU_HOUR_USD = 0.008
_ECR_GB_MONTH_USD = 0.10
_CLOUDWATCH_LOG_GB_USD = 0.50
_PUBLIC_IPV4_HOUR_USD = 0.005
_HOURS_PER_MONTH = 730
_DEFAULT_ECR_GB = 0.5
_DEFAULT_LOG_GB_PER_MONTH = 1.0
_DEFAULT_LCU = 1.0
_DEFAULT_STARTER_CREDIT_USD = 100.0


@dataclass(frozen=True)
class TerraformBundle:
    """A deterministic Terraform root module plus its preflight metadata."""

    files: dict[str, str]
    name_prefix: str
    project_slug: str
    project_id: str
    deployment_id: str
    aws_region: str
    cpu: int
    memory: int
    desired_count: int
    container_port: int
    health_check_path: str
    estimated_monthly_usd: float
    resources: tuple[str, ...] = field(default_factory=tuple)
    data_sources: tuple[str, ...] = field(default_factory=tuple)

    def file_tree(self) -> dict[str, str]:
        """Return a stable copy of the file mapping."""
        return dict(self.files)

    def resource_list(self) -> list[dict[str, str]]:
        return [
            {"address": address, "kind": address.split(".", 1)[0]}
            for address in self.resources
        ]

    @property
    def resource_addresses(self) -> list[str]:
        return list(self.resources)


@dataclass(frozen=True)
class PreflightSummary:
    """Read-only deployment estimate suitable for an API response."""

    name_prefix: str
    aws_region: str
    resources: list[dict[str, str]]
    data_sources: list[str]
    cpu: int
    memory: int
    desired_count: int
    estimated_monthly_usd: float
    starter_credit_usd: float
    remaining_starter_credit_usd: float
    within_starter_credits: bool
    notes: list[str]
    max_tasks: int | None = None
    estimated_monthly_max_usd: float | None = None

    @property
    def resource_addresses(self) -> list[str]:
        return [item["address"] for item in self.resources]

    @property
    def estimated_monthly_cost_usd(self) -> float:
        return self.estimated_monthly_usd

    @property
    def credits_sufficient(self) -> bool:
        return self.within_starter_credits

    def as_dict(self) -> dict[str, Any]:
        return {
            "name_prefix": self.name_prefix,
            "aws_region": self.aws_region,
            "resources": list(self.resources),
            "data_sources": list(self.data_sources),
            "cpu": self.cpu,
            "memory": self.memory,
            "desired_count": self.desired_count,
            "estimated_monthly_usd": self.estimated_monthly_usd,
            "estimated_monthly_cost_usd": self.estimated_monthly_usd,
            "starter_credit_usd": self.starter_credit_usd,
            "remaining_starter_credit_usd": self.remaining_starter_credit_usd,
            "within_starter_credits": self.within_starter_credits,
            "credits_sufficient": self.within_starter_credits,
            "notes": list(self.notes),
            "max_tasks": self.max_tasks,
            "estimated_monthly_max_usd": self.estimated_monthly_max_usd,
        }


def project_slug(name: str, *, max_length: int = _SLUG_MAX_LENGTH) -> str:
    """Return a DNS-safe, length-bounded project slug."""
    value = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    value = re.sub(r"-{2,}", "-", value)
    if not value:
        value = "app"
    if len(value) > max_length:
        value = value[:max_length].rstrip("-")
    return value or "app"


def _short_id(deployment_id: str) -> str:
    compact = re.sub(r"[^a-z0-9]", "", (deployment_id or "").lower())
    if len(compact) >= _SHORT_ID_LENGTH:
        return compact[:_SHORT_ID_LENGTH]
    digest = hashlib.sha256((deployment_id or "deployment").encode("utf-8")).hexdigest()
    return digest[:_SHORT_ID_LENGTH]


def deployment_resource_name(project_name: str, deployment_id: str) -> str:
    """Build the strict ``cloudforge-<slug>-<short-id>`` resource name."""
    return f"{_NAME_PREFIX}{project_slug(project_name)}-{_short_id(deployment_id)}"


def normalize_fargate_resources(
    cpu: int | None, memory: int | None
) -> tuple[int, int]:
    """Return a valid Fargate CPU/memory pair, or 256/512 by default.

    An unmeasured or invalid pair falls back to the documented default rather
    than emitting a task definition the ECS API will reject.
    """
    if cpu is None and memory is None:
        return _DEFAULT_CPU, _DEFAULT_MEMORY
    if cpu is None:
        # Memory without CPU cannot be trusted; use the documented default.
        return _DEFAULT_CPU, _DEFAULT_MEMORY
    allowed_memory = FARGATE_MEMORY_MIB.get(cpu)
    if allowed_memory is None:
        return _DEFAULT_CPU, _DEFAULT_MEMORY
    if memory is None:
        return cpu, allowed_memory[0]
    if memory not in allowed_memory:
        return _DEFAULT_CPU, _DEFAULT_MEMORY
    return cpu, memory


def _normalize_env_vars(env_vars: dict[str, str] | None) -> dict[str, str]:
    if not env_vars:
        return {}
    if len(env_vars) > 32:
        raise ValueError("at most 32 environment variables are allowed")
    normalized: dict[str, str] = {}
    for raw_key, raw_value in env_vars.items():
        key = str(raw_key).strip()
        value = str(raw_value)
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key):
            raise ValueError(f"invalid environment variable name {key!r}")
        if key == "PORT":
            raise ValueError("PORT is managed by CloudForge")
        if len(value) > 2048:
            raise ValueError(f"environment variable {key} is too long")
        if any(ord(ch) < 0x20 and ch not in "\n\t" for ch in value):
            raise ValueError(f"environment variable {key} contains control characters")
        normalized[key] = value
    return normalized


def _estimate_monthly_cost(
    cpu: int, memory: int, desired_count: int
) -> float:
    vcpu = cpu / 1024.0
    memory_gb = memory / 1024.0
    tasks = max(1, desired_count)
    fargate = (
        _FARGATE_VCPU_HOUR_USD * vcpu + _FARGATE_GB_HOUR_USD * memory_gb
    ) * _HOURS_PER_MONTH * tasks
    alb = (_ALB_HOUR_USD + _ALB_LCU_HOUR_USD * _DEFAULT_LCU) * _HOURS_PER_MONTH
    ecr = _ECR_GB_MONTH_USD * _DEFAULT_ECR_GB
    logs = _CLOUDWATCH_LOG_GB_USD * _DEFAULT_LOG_GB_PER_MONTH
    public_ipv4 = _PUBLIC_IPV4_HOUR_USD * _HOURS_PER_MONTH * tasks
    return round(fargate + alb + ecr + logs + public_ipv4, 2)


def _clean(value: str) -> str:
    return textwrap.dedent(value).strip() + "\n"


def _hcl(value: str) -> str:
    """Quote an HCL string safely, including template interpolation escapes."""
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
        .replace("${", "$${")
        .replace("%{", "%%{")
    )
    return f'"{escaped}"'


def compile_terraform_bundle(
    *,
    project_name: str,
    project_id: str,
    deployment_id: str,
    aws_region: str,
    cpu: int | None = None,
    memory: int | None = None,
    desired_count: int = 1,
    container_port: int = _DEFAULT_CONTAINER_PORT,
    health_check_path: str = _DEFAULT_HEALTH_PATH,
    log_retention_days: int = _DEFAULT_LOG_RETENTION,
    image_tag: str = _DEFAULT_IMAGE_TAG,
    environment: str = "prod",
    env_vars: dict[str, str] | None = None,
) -> TerraformBundle:
    """Compile a deterministic ECS Fargate + ALB + ECR Terraform root module."""
    cpu, memory = normalize_fargate_resources(cpu, memory)
    name = deployment_resource_name(project_name, deployment_id)
    slug = project_slug(project_name)
    desired = max(1, min(int(desired_count or 1), 10))
    port = int(container_port or _DEFAULT_CONTAINER_PORT)
    health_path = health_check_path or _DEFAULT_HEALTH_PATH
    if not health_path.startswith("/"):
        health_path = f"/{health_path}"
    retention = int(log_retention_days or _DEFAULT_LOG_RETENTION)
    tag = image_tag or _DEFAULT_IMAGE_TAG
    env = _normalize_env_vars(env_vars)
    env_items = [
        "{\n                name  = \"PORT\"\n"
        "                value = tostring(var.container_port)\n              }"
    ]
    for key, value in sorted(env.items()):
        env_items.append(
            "{\n"
            f"                name  = {_hcl(key)}\n"
            f"                value = {_hcl(value)}\n"
            "              }"
        )
    env_block = "[\n              " + ",\n              ".join(env_items) + "\n            ]"

    versions = _clean(
        f"""
        terraform {{
          required_version = ">= 1.6.0"

          required_providers {{
            aws = {{
              source  = "hashicorp/aws"
              version = "{AWS_PROVIDER_CONSTRAINT}"
            }}
          }}
        }}

        provider "aws" {{
          region = var.aws_region

          default_tags {{
            tags = local.tags
          }}
        }}
        """
    )

    variables = _clean(
        f"""
        variable "aws_region" {{
          description = "AWS region for the deployed service."
          type        = string
        }}

        variable "project_id" {{
          description = "CloudForge project identifier used for tags."
          type        = string
        }}

        variable "deployment_id" {{
          description = "CloudForge deployment identifier used for tags."
          type        = string
        }}

        variable "container_port" {{
          description = "Port exposed by the application container."
          type        = number
          default     = {port}
        }}

        variable "image_tag" {{
          description = "ECR image tag to deploy."
          type        = string
          default     = {_hcl(tag)}
        }}

        variable "desired_count" {{
          description = "Number of Fargate tasks to run."
          type        = number
          default     = {desired}
        }}

        variable "environment" {{
          description = "Deployment environment tag."
          type        = string
          default     = {_hcl(environment)}
        }}
        """
    )

    main = _clean(
        f"""
        locals {{
          name = {_hcl(name)}

          tags = {{
            ManagedBy    = {_hcl(MANAGED_BY_TAG)}
            ProjectId    = var.project_id
            DeploymentId = var.deployment_id
            Environment  = var.environment
          }}
        }}

        data "aws_vpc" "default" {{
          default = true
        }}

        data "aws_subnets" "default" {{
          filter {{
            name   = "vpc-id"
            values = [data.aws_vpc.default.id]
          }}
        }}

        resource "aws_ecr_repository" "app" {{
          #checkov:skip=CKV_AWS_136:ECR uses AWS-managed AES-256 (KMS out of scope).
          name                 = local.name
          image_tag_mutability = "IMMUTABLE"
          force_delete         = true

          image_scanning_configuration {{
            scan_on_push = true
          }}

          encryption_configuration {{
            encryption_type = "AES256"
          }}

          tags = local.tags
        }}

        resource "aws_cloudwatch_log_group" "app" {{
          #checkov:skip=CKV_AWS_158:Starter uses CloudWatch-managed encryption (no KMS).
          name              = "/ecs/${{local.name}}"
          retention_in_days = {retention}
          tags              = local.tags
        }}

        resource "aws_iam_role" "execution" {{
          name = "${{local.name}}-exec"

          assume_role_policy = jsonencode({{
            Version = "2012-10-17"
            Statement = [{{
              Effect    = "Allow"
              Principal = {{ Service = "ecs-tasks.amazonaws.com" }}
              Action    = "sts:AssumeRole"
            }}]
          }})

          tags = local.tags
        }}

        resource "aws_iam_role_policy_attachment" "execution" {{
          role       = aws_iam_role.execution.name
          policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
        }}

        resource "aws_iam_role" "task" {{
          name = "${{local.name}}-task"

          assume_role_policy = jsonencode({{
            Version = "2012-10-17"
            Statement = [{{
              Effect    = "Allow"
              Principal = {{ Service = "ecs-tasks.amazonaws.com" }}
              Action    = "sts:AssumeRole"
            }}]
          }})

          tags = local.tags
        }}

        resource "aws_security_group" "alb" {{
          name        = "${{local.name}}-alb"
          description = "CloudForge ALB ingress and service egress"
          vpc_id      = data.aws_vpc.default.id

          tags = local.tags
        }}

        resource "aws_security_group" "service" {{
          name        = "${{local.name}}-svc"
          description = "CloudForge application task ingress"
          vpc_id      = data.aws_vpc.default.id

          tags = local.tags
        }}

        resource "aws_vpc_security_group_ingress_rule" "alb_http" {{
          #checkov:skip=CKV_AWS_260:HTTP is exposed until ACM cert and HTTPS are set up.
          security_group_id = aws_security_group.alb.id
          description       = "Public HTTP"
          from_port         = 80
          to_port           = 80
          ip_protocol       = "tcp"
          cidr_ipv4         = "0.0.0.0/0"

          tags = local.tags
        }}

        resource "aws_vpc_security_group_egress_rule" "alb_to_service" {{
          security_group_id            = aws_security_group.alb.id
          description                  = "To application tasks"
          from_port                    = var.container_port
          to_port                      = var.container_port
          ip_protocol                  = "tcp"
          referenced_security_group_id = aws_security_group.service.id

          tags = local.tags
        }}

        resource "aws_vpc_security_group_ingress_rule" "service_from_alb" {{
          security_group_id            = aws_security_group.service.id
          description                  = "From the ALB only"
          from_port                    = var.container_port
          to_port                      = var.container_port
          ip_protocol                  = "tcp"
          referenced_security_group_id = aws_security_group.alb.id

          tags = local.tags
        }}

        resource "aws_vpc_security_group_egress_rule" "service_all" {{
          security_group_id = aws_security_group.service.id
          description       = "Outbound application traffic"
          ip_protocol       = "-1"
          cidr_ipv4         = "0.0.0.0/0"

          tags = local.tags
        }}

        resource "aws_lb" "app" {{
          #checkov:skip=CKV_AWS_91:Access logging bucket not provisioned in starter.
          #checkov:skip=CKV_AWS_150:Deletion protection off enables 1-click teardown.
          #checkov:skip=CKV2_AWS_20:HTTP listener runs until an ACM certificate exists.
          #checkov:skip=CKV2_AWS_28:WAF association is out of scope for the starter.
          name                       = local.name
          internal                   = false
          load_balancer_type         = "application"
          security_groups            = [aws_security_group.alb.id]
          subnets                    = data.aws_subnets.default.ids
          drop_invalid_header_fields = true

          tags = local.tags
        }}

        resource "aws_lb_target_group" "app" {{
          #checkov:skip=CKV_AWS_378:Target tasks run HTTP behind the ALB.
          name        = local.name
          port        = var.container_port
          protocol    = "HTTP"
          target_type = "ip"
          vpc_id      = data.aws_vpc.default.id

          health_check {{
            enabled             = true
            healthy_threshold   = 2
            unhealthy_threshold = 3
            interval            = 30
            matcher             = "200-399"
            path                = {_hcl(health_path)}
            protocol            = "HTTP"
            timeout             = 5
          }}

          tags = local.tags
        }}

        resource "aws_lb_listener" "http" {{
          #checkov:skip=CKV_AWS_2:HTTP listener runs until an ACM certificate exists.
          #checkov:skip=CKV_AWS_103:HTTP listener; TLS policy applies after HTTPS.
          load_balancer_arn = aws_lb.app.arn
          port              = 80
          protocol          = "HTTP"

          default_action {{
            type             = "forward"
            target_group_arn = aws_lb_target_group.app.arn
          }}

          tags = local.tags
        }}

        resource "aws_ecs_cluster" "app" {{
          name = local.name

          setting {{
            name  = "containerInsights"
            value = "enabled"
          }}

          tags = local.tags
        }}

        resource "aws_ecs_task_definition" "app" {{
          family                   = local.name
          requires_compatibilities = ["FARGATE"]
          network_mode             = "awsvpc"
          cpu                      = "{cpu}"
          memory                   = "{memory}"
          execution_role_arn       = aws_iam_role.execution.arn
          task_role_arn            = aws_iam_role.task.arn

          container_definitions = jsonencode([
            {{
              name      = local.name
              image     = "${{aws_ecr_repository.app.repository_url}}:${{var.image_tag}}"
              essential = true

              portMappings = [{{
                containerPort = var.container_port
                hostPort      = var.container_port
                protocol      = "tcp"
              }}]

              environment = {env_block}

              logConfiguration = {{
                logDriver = "awslogs"
                options = {{
                  "awslogs-group"         = aws_cloudwatch_log_group.app.name
                  "awslogs-region"        = var.aws_region
                  "awslogs-stream-prefix" = "ecs"
                }}
              }}
            }}
          ])

          tags = local.tags
        }}

        resource "aws_ecs_service" "app" {{
          #checkov:skip=CKV_AWS_333:Tasks need a public IP to pull images (no NAT).
          name                               = local.name
          cluster                            = aws_ecs_cluster.app.id
          task_definition                    = aws_ecs_task_definition.app.arn
          desired_count                      = var.desired_count
          launch_type                        = "FARGATE"
          health_check_grace_period_seconds  = 120
          enable_execute_command             = false

          # Report a rollout that keeps failing instead of retrying forever.
          deployment_circuit_breaker {{
            enable   = true
            rollback = false
          }}

          network_configuration {{
            subnets          = data.aws_subnets.default.ids
            security_groups  = [aws_security_group.service.id]
            assign_public_ip = true
          }}

          load_balancer {{
            target_group_arn = aws_lb_target_group.app.arn
            container_name   = local.name
            container_port   = var.container_port
          }}

          depends_on = [
            aws_lb_listener.http,
            aws_iam_role_policy_attachment.execution,
          ]

          tags = local.tags
        }}
        """
    )

    outputs = _clean(
        """
        output "public_url" {
          description = "Public ALB URL for the deployed application."
          value       = "http://${aws_lb.app.dns_name}"
        }

        output "ecr_repository_url" {
          description = "ECR repository used for the application image."
          value       = aws_ecr_repository.app.repository_url
        }

        output "ecs_cluster_name" {
          description = "ECS cluster name."
          value       = aws_ecs_cluster.app.name
        }

        output "ecs_service_name" {
          description = "ECS service name."
          value       = aws_ecs_service.app.name
        }

        output "alb_arn_suffix" {
          description = "ALB ARN suffix used for CloudWatch dimensions."
          value       = aws_lb.app.arn_suffix
        }

        output "target_group_arn_suffix" {
          description = "Target group ARN suffix used for CloudWatch dimensions."
          value       = aws_lb_target_group.app.arn_suffix
        }
        """
    )

    files = {
        "versions.tf": versions,
        "variables.tf": variables,
        "main.tf": main,
        "outputs.tf": outputs,
        "terraform.tfvars.json": json.dumps(
            {
                "aws_region": aws_region,
                "container_port": port,
                "deployment_id": deployment_id,
                "desired_count": desired,
                "environment": environment,
                "image_tag": tag,
                "project_id": project_id,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    }
    resources, data_sources = _index_blocks(files)
    return TerraformBundle(
        files=files,
        name_prefix=name,
        project_slug=slug,
        project_id=project_id,
        deployment_id=deployment_id,
        aws_region=aws_region,
        cpu=cpu,
        memory=memory,
        desired_count=desired,
        container_port=port,
        health_check_path=health_path,
        estimated_monthly_usd=_estimate_monthly_cost(cpu, memory, desired),
        resources=resources,
        data_sources=data_sources,
    )


_BLOCK_RE = re.compile(
    r'^\s*(resource|data)\s+"([^"]+)"\s+"([^"]+)"\s*\{', re.MULTILINE
)


def _index_blocks(files: dict[str, str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    resources: list[str] = []
    data_sources: list[str] = []
    for content in files.values():
        for match in _BLOCK_RE.finditer(content):
            kind, block_type, name = match.groups()
            address = f"{block_type}.{name}"
            if kind == "data":
                data_sources.append(f"data.{address}")
            else:
                resources.append(address)
    return tuple(sorted(resources)), tuple(sorted(data_sources))


def build_preflight_summary(
    bundle: TerraformBundle,
    *,
    starter_credit_usd: float = _DEFAULT_STARTER_CREDIT_USD,
    max_tasks: int | None = None,
) -> PreflightSummary:
    """Summarize resources and cost without touching AWS or the filesystem.

    The readiness check compares the deterministic monthly estimate against the
    AWS ``$100`` starter-credit budget. It is deliberately conservative and
    does not claim that a credit balance has been queried.

    ``max_tasks`` is the autoscaler's upper bound. When it is above the starting
    task count, the credit check uses the cost of running at that bound.
    """
    credit = round(float(starter_credit_usd), 2)
    estimate = round(float(bundle.estimated_monthly_usd), 2)
    remaining = round(max(0.0, credit - estimate), 2)
    ceiling = None
    if max_tasks is not None and max_tasks > bundle.desired_count:
        ceiling = _estimate_monthly_cost(bundle.cpu, bundle.memory, max_tasks)
    within = (estimate if ceiling is None else ceiling) <= credit
    notes = [
        "Estimate uses us-east-1 on-demand list prices and one ALB LCU.",
        "It excludes data transfer, NAT gateways, and unexpected task restarts.",
    ]
    if ceiling is not None:
        notes.append(
            f"Autoscaling can run up to {max_tasks} tasks, about ${ceiling:.2f} "
            "for a full month at that size."
        )
    if within:
        notes.append("Estimated first-month cost fits within the $100 starter credit budget.")
    else:
        notes.append("Estimated first-month cost exceeds the $100 starter credit budget.")
    return PreflightSummary(
        name_prefix=bundle.name_prefix,
        aws_region=bundle.aws_region,
        resources=bundle.resource_list(),
        data_sources=list(bundle.data_sources),
        cpu=bundle.cpu,
        memory=bundle.memory,
        desired_count=bundle.desired_count,
        estimated_monthly_usd=estimate,
        starter_credit_usd=credit,
        remaining_starter_credit_usd=remaining,
        within_starter_credits=within,
        notes=notes,
        max_tasks=max_tasks,
        estimated_monthly_max_usd=ceiling,
    )


__all__ = [
    "AWS_PROVIDER_CONSTRAINT",
    "FARGATE_MEMORY_MIB",
    "MANAGED_BY_TAG",
    "PreflightSummary",
    "TerraformBundle",
    "build_preflight_summary",
    "compile_terraform_bundle",
    "deployment_resource_name",
    "normalize_fargate_resources",
    "project_slug",
]
