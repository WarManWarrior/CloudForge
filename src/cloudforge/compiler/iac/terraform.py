"""Terraform module and environment-root rendering for Sprint 11E."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from cloudforge.compiler.iac.backing_services import DataServices
from cloudforge.contracts.models import CalibrationBounds, CompilerConfig, Phase1Artifacts

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "iac"


def _versions(helm: bool = False) -> str:
    env = Environment(  # nosec B701
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
    )
    return env.get_template("terraform/versions.tf.j2").render(helm=helm)


_VERSIONS = _versions(False)


def _clean(value: str) -> str:
    return textwrap.dedent(value).strip() + "\n"


def _network_module(config: CompilerConfig) -> dict[str, str]:
    main = _clean(
        """
        data "aws_availability_zones" "available" {
          #checkov:skip=CKV_AWS_394:only the first three zones are used; new zones do not change the result
          state                  = "available"
          all_availability_zones = false
          filter {
            name   = "opt-in-status"
            values = ["opt-in-not-required"]
          }
        }

        locals {
          azs              = slice(data.aws_availability_zones.available.names, 0, var.az_count)
          public_subnets   = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i)]
          private_subnets  = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i + 10)]
          isolated_subnets = [for i, _ in local.azs : cidrsubnet(var.vpc_cidr, 8, i + 20)]
        }

        resource "aws_vpc" "this" {
          cidr_block           = var.vpc_cidr
          enable_dns_support   = true
          enable_dns_hostnames = true

          tags = merge(var.tags, { Name = "${var.name_prefix}-vpc" })
        }

        resource "aws_default_security_group" "default" {
          vpc_id = aws_vpc.this.id
          tags   = merge(var.tags, { Name = "${var.name_prefix}-default-deny" })
        }

        data "aws_caller_identity" "current" {}

        resource "aws_kms_key" "flow_logs" {
          #checkov:skip=CKV2_AWS_64:KMS key policy is managed by the account security baseline
          description             = "${var.name_prefix} VPC flow log key"
          deletion_window_in_days = 7
          enable_key_rotation     = true
          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
              Action    = "kms:*"
              Resource  = "*"
            }]
          })
        }

        resource "aws_cloudwatch_log_group" "flow_logs" {
          name              = "/aws/vpc/${var.name_prefix}/flow-logs"
          retention_in_days = var.flow_log_retention_days
          kms_key_id        = aws_kms_key.flow_logs.arn
        }

        resource "aws_flow_log" "this" {
          iam_role_arn             = aws_iam_role.flow_logs.arn
          log_destination          = aws_cloudwatch_log_group.flow_logs.arn
          traffic_type             = "ALL"
          vpc_id                   = aws_vpc.this.id
          max_aggregation_interval = 60
        }

        resource "aws_iam_role" "flow_logs" {
          name = "${var.name_prefix}-vpc-flow-logs"

          assume_role_policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { Service = "vpc-flow-logs.amazonaws.com" }
              Action    = "sts:AssumeRole"
            }]
          })
        }

        resource "aws_iam_role_policy" "flow_logs" {
          name = "${var.name_prefix}-vpc-flow-logs"
          role = aws_iam_role.flow_logs.id

          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect = "Allow"
              Action = [
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:PutLogEvents",
                "logs:DescribeLogGroups",
                "logs:DescribeLogStreams"
              ]
              Resource = "${aws_cloudwatch_log_group.flow_logs.arn}:*"
            }]
          })
        }

        resource "aws_subnet" "public" {
          count                   = length(local.azs)
          vpc_id                  = aws_vpc.this.id
          cidr_block              = local.public_subnets[count.index]
          availability_zone       = local.azs[count.index]
          map_public_ip_on_launch = false

          tags = merge(var.tags, {
            Name = "${var.name_prefix}-public-${local.azs[count.index]}"
            Tier = "public"
          })
        }

        resource "aws_subnet" "private" {
          count             = length(local.azs)
          vpc_id            = aws_vpc.this.id
          cidr_block        = local.private_subnets[count.index]
          availability_zone = local.azs[count.index]

          tags = merge(var.tags, {
            Name = "${var.name_prefix}-private-${local.azs[count.index]}"
            Tier = "private"
          })
        }

        resource "aws_subnet" "isolated" {
          count             = length(local.azs)
          vpc_id            = aws_vpc.this.id
          cidr_block        = local.isolated_subnets[count.index]
          availability_zone = local.azs[count.index]

          tags = merge(var.tags, {
            Name = "${var.name_prefix}-isolated-${local.azs[count.index]}"
            Tier = "isolated-data"
          })
        }

        resource "aws_internet_gateway" "this" {
          vpc_id = aws_vpc.this.id
          tags   = merge(var.tags, { Name = "${var.name_prefix}-igw" })
        }

        resource "aws_eip" "nat" {
          count  = var.single_nat_gateway ? 1 : length(local.azs)
          domain = "vpc"
          tags   = merge(var.tags, { Name = "${var.name_prefix}-nat-eip-${count.index}" })
        }

        resource "aws_nat_gateway" "this" {
          count         = var.single_nat_gateway ? 1 : length(local.azs)
          allocation_id = aws_eip.nat[count.index].id
          subnet_id     = aws_subnet.public[count.index % length(aws_subnet.public)].id
          tags          = merge(var.tags, { Name = "${var.name_prefix}-nat-${count.index}" })
        }

        resource "aws_route_table" "public" {
          vpc_id = aws_vpc.this.id
          route {
            cidr_block = "0.0.0.0/0"
            gateway_id = aws_internet_gateway.this.id
          }
          tags = merge(var.tags, { Name = "${var.name_prefix}-public" })
        }

        resource "aws_route_table_association" "public" {
          count          = length(aws_subnet.public)
          subnet_id      = aws_subnet.public[count.index].id
          route_table_id = aws_route_table.public.id
        }

        resource "aws_route_table" "private" {
          count  = length(local.azs)
          vpc_id = aws_vpc.this.id
          tags   = merge(var.tags, { Name = "${var.name_prefix}-private-${count.index}" })
        }

        resource "aws_route" "private_nat" {
          count                  = length(local.azs)
          route_table_id         = aws_route_table.private[count.index].id
          destination_cidr_block = "0.0.0.0/0"
          nat_gateway_id         = aws_nat_gateway.this[var.single_nat_gateway ? 0 : count.index].id
        }

        resource "aws_route_table_association" "private" {
          count          = length(aws_subnet.private)
          subnet_id      = aws_subnet.private[count.index].id
          route_table_id = aws_route_table.private[count.index].id
        }

        resource "aws_route_table" "isolated" {
          vpc_id = aws_vpc.this.id
          tags   = merge(var.tags, { Name = "${var.name_prefix}-isolated" })
        }

        resource "aws_route_table_association" "isolated" {
          count          = length(aws_subnet.isolated)
          subnet_id      = aws_subnet.isolated[count.index].id
          route_table_id = aws_route_table.isolated.id
        }
        """
    )
    variables = _clean(
        """
        variable "name_prefix" {
          type = string
        }
        variable "vpc_cidr" {
          type    = string
          default = "10.40.0.0/16"
        }
        variable "az_count" {
          type    = number
          default = 3
        }
        variable "single_nat_gateway" {
          type    = bool
          default = false
        }
        variable "flow_log_retention_days" {
          type    = number
          default = 365
        }
        variable "tags" {
          type    = map(string)
          default = {}
        }
        """
    )
    outputs = _clean(
        """
        output "vpc_id" { value = aws_vpc.this.id }
        output "public_subnet_ids" { value = aws_subnet.public[*].id }
        output "private_subnet_ids" { value = aws_subnet.private[*].id }
        output "isolated_subnet_ids" { value = aws_subnet.isolated[*].id }
        output "vpc_cidr" { value = aws_vpc.this.cidr_block }
        """
    )
    return {
        "infra/modules/network/main.tf": main,
        "infra/modules/network/variables.tf": variables,
        "infra/modules/network/outputs.tf": outputs,
        "infra/modules/network/versions.tf": _VERSIONS,
    }


def _edge_module(config: CompilerConfig) -> dict[str, str]:
    main = _clean(
        """
        data "aws_ec2_managed_prefix_list" "cloudfront" {
          name = "com.amazonaws.global.cloudfront.origin-facing"
        }

        data "aws_caller_identity" "current" {}

        resource "aws_kms_key" "logs" {
          #checkov:skip=CKV2_AWS_64:KMS key policy is managed by the account security baseline
          description             = "${var.name_prefix} edge logs"
          deletion_window_in_days = 7
          enable_key_rotation     = true
          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
              Action    = "kms:*"
              Resource  = "*"
            }]
          })
        }

        resource "aws_s3_bucket" "logs" {
          #checkov:skip=CKV_AWS_18:access logging requires a separate log-archive bucket and account baseline
          #checkov:skip=CKV_AWS_144:cross-region replication is an operator disaster-recovery decision
          #checkov:skip=CKV2_AWS_62:S3 event notifications are not required for an ALB/CloudFront log bucket
          bucket = "${var.name_prefix}-edge-logs"
        }

        resource "aws_s3_bucket_versioning" "logs" {
          bucket = aws_s3_bucket.logs.id
          versioning_configuration {
            status = "Enabled"
          }
        }

        resource "aws_s3_bucket_lifecycle_configuration" "logs" {
          bucket = aws_s3_bucket.logs.id
          rule {
            id     = "expire-logs"
            status = "Enabled"
            filter {}
            expiration {
              days = 365
            }
            abort_incomplete_multipart_upload {
              days_after_initiation = 7
            }
          }
        }

        resource "aws_s3_bucket_public_access_block" "logs" {
          bucket                  = aws_s3_bucket.logs.id
          block_public_acls       = true
          block_public_policy     = true
          ignore_public_acls      = true
          restrict_public_buckets = true
        }

        resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
          bucket = aws_s3_bucket.logs.id
          rule {
            apply_server_side_encryption_by_default {
              sse_algorithm     = "aws:kms"
              kms_master_key_id = aws_kms_key.logs.arn
            }
          }
        }

        resource "aws_wafv2_web_acl" "cloudfront" {
          provider    = aws
          name        = "${var.name_prefix}-cloudfront-waf"
          description = "CloudForge managed OWASP + rate limiting"
          scope       = "CLOUDFRONT"

          default_action {
            allow {}
          }

          rule {
            name     = "aws-common"
            priority = 1
            override_action {
              none {}
            }
            statement {
              managed_rule_group_statement {
                name        = "AWSManagedRulesCommonRuleSet"
                vendor_name = "AWS"
              }
            }
            visibility_config {
              cloudwatch_metrics_enabled = true
              metric_name                = "${var.name_prefix}-common"
              sampled_requests_enabled   = true
            }
          }

          rule {
            name     = "known-bad-inputs"
            priority = 2
            override_action {
              none {}
            }
            statement {
              managed_rule_group_statement {
                name        = "AWSManagedRulesKnownBadInputsRuleSet"
                vendor_name = "AWS"
              }
            }
            visibility_config {
              cloudwatch_metrics_enabled = true
              metric_name                = "${var.name_prefix}-known-bad"
              sampled_requests_enabled   = true
            }
          }

          rule {
            name     = "ip-rate-limit"
            priority = 3
            action {
              block {}
            }
            statement {
              rate_based_statement {
                limit              = var.waf_rate_limit
                aggregate_key_type = "IP"
              }
            }
            visibility_config {
              cloudwatch_metrics_enabled = true
              metric_name                = "${var.name_prefix}-rate"
              sampled_requests_enabled   = true
            }
          }

          visibility_config {
            cloudwatch_metrics_enabled = true
            metric_name                = "${var.name_prefix}-waf"
            sampled_requests_enabled   = true
          }
        }

        resource "aws_cloudwatch_log_group" "waf_cloudfront" {
          name              = "aws-waf-logs-${var.name_prefix}-cloudfront"
          retention_in_days = 365
          kms_key_id        = aws_kms_key.logs.arn
        }

        resource "aws_wafv2_web_acl_logging_configuration" "cloudfront" {
          resource_arn            = aws_wafv2_web_acl.cloudfront.arn
          log_destination_configs = [aws_cloudwatch_log_group.waf_cloudfront.arn]
        }

        resource "aws_wafv2_web_acl" "regional" {
          name        = "${var.name_prefix}-alb-waf"
          description = "CloudForge regional WAF for ALB"
          scope       = "REGIONAL"

          default_action {
            allow {}
          }
          rule {
            name     = "aws-common"
            priority = 1
            override_action {
              none {}
            }
            statement {
              managed_rule_group_statement {
                name        = "AWSManagedRulesCommonRuleSet"
                vendor_name = "AWS"
              }
            }
            visibility_config {
              cloudwatch_metrics_enabled = true
              metric_name                = "${var.name_prefix}-alb-common"
              sampled_requests_enabled   = true
            }
          }
          rule {
            name     = "known-bad-inputs"
            priority = 2
            override_action {
              none {}
            }
            statement {
              managed_rule_group_statement {
                name        = "AWSManagedRulesKnownBadInputsRuleSet"
                vendor_name = "AWS"
              }
            }
            visibility_config {
              cloudwatch_metrics_enabled = true
              metric_name                = "${var.name_prefix}-alb-known-bad"
              sampled_requests_enabled   = true
            }
          }
          visibility_config {
            cloudwatch_metrics_enabled = true
            metric_name                = "${var.name_prefix}-alb-waf"
            sampled_requests_enabled   = true
          }
        }

        resource "aws_cloudwatch_log_group" "waf_regional" {
          name              = "aws-waf-logs-${var.name_prefix}-regional"
          retention_in_days = 365
          kms_key_id        = aws_kms_key.logs.arn
        }

        resource "aws_wafv2_web_acl_logging_configuration" "regional" {
          resource_arn            = aws_wafv2_web_acl.regional.arn
          log_destination_configs = [aws_cloudwatch_log_group.waf_regional.arn]
        }

        resource "aws_security_group" "alb" {
          name        = "${var.name_prefix}-alb"
          description = "ALB ingress from CloudFront only"
          vpc_id      = var.vpc_id

          ingress {
            description     = "CloudFront to ALB HTTP"
            from_port       = 80
            to_port         = 80
            protocol        = "tcp"
            prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
          }

          ingress {
            description     = "CloudFront to ALB HTTPS"
            from_port       = 443
            to_port         = 443
            protocol        = "tcp"
            prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
          }

          egress {
            description = "ALB to private workloads"
            from_port   = 0
            to_port     = 0
            protocol    = "-1"
            cidr_blocks = ["10.0.0.0/8"]
          }

          tags = merge(var.tags, { Name = "${var.name_prefix}-alb" })
        }

        resource "aws_lb" "this" {
          #checkov:skip=CKV2_AWS_76:the attached web ACL includes AWSManagedRulesKnownBadInputsRuleSet
          name                       = substr("${var.name_prefix}-alb", 0, 32)
          internal                   = false
          load_balancer_type         = "application"
          security_groups            = [aws_security_group.alb.id]
          subnets                    = var.public_subnet_ids
          drop_invalid_header_fields = true
          enable_deletion_protection = var.enable_deletion_protection

          access_logs {
            bucket  = aws_s3_bucket.logs.id
            enabled = true
          }

          tags = merge(var.tags, { Name = "${var.name_prefix}-alb" })
        }

        resource "aws_wafv2_web_acl_association" "alb" {
          resource_arn = aws_lb.this.arn
          web_acl_arn  = aws_wafv2_web_acl.regional.arn
        }

        resource "aws_lb_listener" "http" {
          load_balancer_arn = aws_lb.this.arn
          port              = 80
          protocol          = "HTTP"
          default_action {
            type = "redirect"
            redirect {
              port        = "443"
              protocol    = "HTTPS"
              status_code = "HTTP_301"
            }
          }
        }

        resource "aws_lb_listener" "https" {
          load_balancer_arn = aws_lb.this.arn
          port              = 443
          protocol          = "HTTPS"
          ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
          certificate_arn   = var.certificate_arn
          default_action {
            type             = "forward"
            target_group_arn = aws_lb_target_group.this.arn
          }
        }

        resource "aws_lb_target_group" "this" {
          name        = substr("${var.name_prefix}-tg", 0, 32)
          port        = var.container_port
          protocol    = "HTTP"
          vpc_id      = var.vpc_id
          target_type = "ip"

          health_check {
            path                = var.health_path
            matcher             = "200-399"
            interval            = 15
            timeout             = 5
            healthy_threshold   = 2
            unhealthy_threshold = 3
          }
        }

        resource "aws_cloudfront_response_headers_policy" "security" {
          name = "${var.name_prefix}-security-headers"
          security_headers_config {
            content_type_options {
              override = true
            }
            frame_options {
              frame_option = "DENY"
              override     = true
            }
            strict_transport_security {
              access_control_max_age_sec = 31536000
              include_subdomains         = true
              preload                    = true
              override                   = true
            }
            xss_protection {
              mode_block = true
              protection = true
              override   = true
            }
          }
        }

        resource "aws_cloudfront_distribution" "this" {
          #checkov:skip=CKV_AWS_310:single-origin application; multi-region origin failover is an operator extension
          #checkov:skip=CKV_AWS_374:global application requires unrestricted geo access; WAF rate limits remain enabled
          #checkov:skip=CKV2_AWS_46:S3 bucket is an access-log target, not a CloudFront origin
          #checkov:skip=CKV2_AWS_47:the attached web ACL includes AWSManagedRulesKnownBadInputsRuleSet
          enabled             = true
          is_ipv6_enabled     = true
          default_root_object = "index.html"
          web_acl_id          = aws_wafv2_web_acl.cloudfront.arn
          aliases             = [var.hostname]

          origin {
            domain_name = aws_lb.this.dns_name
            origin_id   = "alb"
            custom_origin_config {
              http_port              = 80
              https_port             = 443
              origin_protocol_policy = "https-only"
              origin_ssl_protocols   = ["TLSv1.2"]
            }
          }

          default_cache_behavior {
            target_origin_id           = "alb"
            viewer_protocol_policy     = "redirect-to-https"
            allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
            cached_methods             = ["GET", "HEAD"]
            response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
            forwarded_values {
              query_string = true
              cookies {
                forward = "all"
              }
            }
            min_ttl     = 0
            default_ttl = 60
            max_ttl     = 300
          }

          viewer_certificate {
            acm_certificate_arn      = var.certificate_arn
            ssl_support_method       = "sni-only"
            minimum_protocol_version = "TLSv1.2_2021"
          }

          restrictions {
            geo_restriction {
              restriction_type = "none"
            }
          }

          logging_config {
            bucket          = aws_s3_bucket.logs.bucket_domain_name
            include_cookies = false
          }
        }
        """
    )
    variables = _clean(
        """
        variable "name_prefix" {
          type = string
        }
        variable "vpc_id" {
          type = string
        }
        variable "public_subnet_ids" {
          type = list(string)
        }
        variable "certificate_arn" {
          type = string
        }
        variable "hostname" {
          type = string
        }
        variable "container_port" {
          type    = number
          default = 8000
        }
        variable "health_path" {
          type    = string
          default = "/healthz"
        }
        variable "waf_rate_limit" {
          type    = number
          default = 2000
        }
        variable "enable_deletion_protection" {
          type    = bool
          default = true
        }
        variable "tags" {
          type    = map(string)
          default = {}
        }
        """
    )
    outputs = _clean(
        """
        output "alb_arn" { value = aws_lb.this.arn }
        output "alb_dns_name" { value = aws_lb.this.dns_name }
        output "cloudfront_domain_name" { value = aws_cloudfront_distribution.this.domain_name }
        output "alb_security_group_id" { value = aws_security_group.alb.id }
        output "target_group_arn" { value = aws_lb_target_group.this.arn }
        """
    )
    return {
        "infra/modules/edge/main.tf": main,
        "infra/modules/edge/variables.tf": variables,
        "infra/modules/edge/outputs.tf": outputs,
        "infra/modules/edge/versions.tf": _VERSIONS,
    }


def _compute_module(config: CompilerConfig) -> dict[str, str]:
    main = _clean(
        """
        data "aws_caller_identity" "current" {}
        data "aws_partition" "current" {}

        locals {
          ec2_arn             = "arn:${data.aws_partition.current.partition}:ec2:*"
          cluster_tag         = "kubernetes.io/cluster/${var.cluster_name}"
          karpenter_resources = ["fleet", "instance", "volume", "network-interface", "launch-template", "spot-instances-request"]
        }

        resource "aws_iam_role" "cluster" {
          name = "${var.name_prefix}-eks-cluster"

          assume_role_policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { Service = "eks.amazonaws.com" }
              Action    = "sts:AssumeRole"
            }]
          })
        }

        resource "aws_iam_role_policy_attachment" "cluster" {
          role       = aws_iam_role.cluster.name
          policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKSClusterPolicy"
        }

        resource "aws_eks_cluster" "this" {
          name     = var.cluster_name
          role_arn = aws_iam_role.cluster.arn
          version  = var.kubernetes_version

          enabled_cluster_log_types = [
            "api",
            "audit",
            "authenticator",
            "controllerManager",
            "scheduler"
          ]

          vpc_config {
            subnet_ids              = var.private_subnet_ids
            endpoint_private_access = true
            endpoint_public_access  = false
          }

          encryption_config {
            provider {
              key_arn = aws_kms_key.eks.arn
            }
            resources = ["secrets"]
          }

          depends_on = [aws_iam_role_policy_attachment.cluster]
        }

        resource "aws_kms_key" "eks" {
          #checkov:skip=CKV2_AWS_64:KMS key policy is managed by the account security baseline
          description             = "${var.name_prefix} EKS secrets"
          deletion_window_in_days = 7
          enable_key_rotation     = true
          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
              Action    = "kms:*"
              Resource  = "*"
            }]
          })
        }

        resource "aws_iam_openid_connect_provider" "this" {
          client_id_list  = ["sts.amazonaws.com"]
          thumbprint_list = ["9e99a48a9960b14926bb7f3b02e22da2b0ab7280"]
          url             = aws_eks_cluster.this.identity[0].oidc[0].issuer
        }

        resource "aws_iam_role" "node" {
          name = "${var.name_prefix}-eks-node"

          assume_role_policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { Service = "ec2.amazonaws.com" }
              Action    = "sts:AssumeRole"
            }]
          })
        }

        resource "aws_iam_role_policy_attachment" "node_worker" {
          role       = aws_iam_role.node.name
          policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKSWorkerNodePolicy"
        }

        resource "aws_iam_role_policy_attachment" "node_cni" {
          role       = aws_iam_role.node.name
          policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEKS_CNI_Policy"
        }

        resource "aws_iam_role_policy_attachment" "node_registry" {
          role       = aws_iam_role.node.name
          policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
        }

        resource "aws_eks_node_group" "default" {
          cluster_name    = aws_eks_cluster.this.name
          node_group_name = "${var.name_prefix}-default"
          node_role_arn   = aws_iam_role.node.arn
          subnet_ids      = var.private_subnet_ids
          instance_types  = var.node_instance_types
          capacity_type   = "ON_DEMAND"

          scaling_config {
            desired_size = var.node_desired_size
            min_size     = var.node_min_size
            max_size     = var.node_max_size
          }

          update_config { max_unavailable = 1 }
          labels = { role = "general" }
        }

        resource "aws_iam_role" "karpenter" {
          name = "${var.name_prefix}-karpenter"

          assume_role_policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { Federated = aws_iam_openid_connect_provider.this.arn }
              Action    = "sts:AssumeRoleWithWebIdentity"
              Condition = {
                StringEquals = {
                  "${replace(aws_eks_cluster.this.identity[0].oidc[0].issuer, "https://", "")}:sub" = "system:serviceaccount:karpenter:karpenter"
                }
              }
            }]
          })
        }

        resource "aws_iam_role_policy" "karpenter" {
          name = "${var.name_prefix}-karpenter"
          role = aws_iam_role.karpenter.id
          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [
              {
                Sid      = "LaunchFromSharedResources"
                Effect   = "Allow"
                Action   = ["ec2:RunInstances", "ec2:CreateFleet"]
                Resource = [for kind in ["image", "snapshot", "security-group", "subnet"] : "${local.ec2_arn}:${kind == "image" || kind == "snapshot" ? "" : "*"}:${kind}/*"]
              },
              {
                Sid      = "LaunchFromClusterTemplates"
                Effect   = "Allow"
                Action   = ["ec2:RunInstances", "ec2:CreateFleet"]
                Resource = "${local.ec2_arn}:*:launch-template/*"
                Condition = {
                  StringEquals = { "aws:ResourceTag/${local.cluster_tag}" = "owned" }
                }
              },
              {
                Sid      = "CreateClusterResources"
                Effect   = "Allow"
                Action   = ["ec2:RunInstances", "ec2:CreateFleet", "ec2:CreateLaunchTemplate"]
                Resource = [for kind in local.karpenter_resources : "${local.ec2_arn}:*:${kind}/*"]
                Condition = {
                  StringEquals = { "aws:RequestTag/${local.cluster_tag}" = "owned" }
                }
              },
              {
                Sid      = "TagClusterResourcesOnCreate"
                Effect   = "Allow"
                Action   = ["ec2:CreateTags"]
                Resource = [for kind in local.karpenter_resources : "${local.ec2_arn}:*:${kind}/*"]
                Condition = {
                  StringEquals = {
                    "aws:RequestTag/${local.cluster_tag}" = "owned"
                    "ec2:CreateAction"                    = ["RunInstances", "CreateFleet", "CreateLaunchTemplate"]
                  }
                }
              },
              {
                Sid      = "DeleteClusterResources"
                Effect   = "Allow"
                Action   = ["ec2:TerminateInstances", "ec2:DeleteLaunchTemplate"]
                Resource = ["${local.ec2_arn}:*:instance/*", "${local.ec2_arn}:*:launch-template/*"]
                Condition = {
                  StringEquals = { "aws:ResourceTag/${local.cluster_tag}" = "owned" }
                }
              },
              {
                Sid    = "ReadOnlyDiscovery"
                Effect = "Allow"
                Action = [
                  "ec2:DescribeAvailabilityZones",
                  "ec2:DescribeImages",
                  "ec2:DescribeInstances",
                  "ec2:DescribeInstanceTypeOfferings",
                  "ec2:DescribeInstanceTypes",
                  "ec2:DescribeLaunchTemplates",
                  "ec2:DescribeSecurityGroups",
                  "ec2:DescribeSpotPriceHistory",
                  "ec2:DescribeSubnets",
                  "pricing:GetProducts"
                ]
                Resource = "*"
              },
              {
                Sid      = "ReadPublicAmiParameters"
                Effect   = "Allow"
                Action   = ["ssm:GetParameter"]
                Resource = "arn:${data.aws_partition.current.partition}:ssm:*::parameter/aws/service/*"
              },
              {
                Sid      = "PassNodeRole"
                Effect   = "Allow"
                Action   = ["iam:PassRole"]
                Resource = aws_iam_role.node.arn
              }
            ]
          })
        }

        resource "helm_release" "karpenter" {
          name             = "karpenter"
          namespace        = "karpenter"
          create_namespace = true
          repository       = "oci://public.ecr.aws/karpenter"
          chart            = "karpenter"
          version          = var.karpenter_version

          set {
            name  = "settings.aws.clusterName"
            value = aws_eks_cluster.this.name
          }
          set {
            name  = "settings.aws.clusterEndpoint"
            value = aws_eks_cluster.this.endpoint
          }
          set {
            name  = "serviceAccount.annotations.eks\\\\.amazonaws\\\\.com/role-arn"
            value = aws_iam_role.karpenter.arn
          }
        }
        """
    )
    variables = _clean(
        """
        variable "name_prefix" {
          type = string
        }
        variable "cluster_name" {
          type = string
        }
        variable "private_subnet_ids" {
          type = list(string)
        }
        variable "kubernetes_version" {
          type    = string
          default = "1.31"
        }
        variable "node_instance_types" {
          type    = list(string)
          default = ["m6i.large"]
        }
        variable "node_desired_size" {
          type    = number
          default = 2
        }
        variable "node_min_size" {
          type    = number
          default = 1
        }
        variable "node_max_size" {
          type    = number
          default = 10
        }
        variable "karpenter_version" {
          type    = string
          default = "1.0.0"
        }
        """
    )
    outputs = _clean(
        """
        output "cluster_name" { value = aws_eks_cluster.this.name }
        output "cluster_endpoint" { value = aws_eks_cluster.this.endpoint }
        output "oidc_provider_arn" { value = aws_iam_openid_connect_provider.this.arn }
        output "node_role_arn" { value = aws_iam_role.node.arn }
        output "karpenter_role_arn" { value = aws_iam_role.karpenter.arn }
        """
    )
    nodepool = _clean(
        """
        apiVersion: karpenter.sh/v1
        kind: NodePool
        metadata:
          name: cloudforge-general
        spec:
          template:
            metadata:
              labels:
                role: cloudforge-workload
            spec:
              requirements:
                - key: karpenter.sh/capacity-type
                  operator: In
                  values: ["on-demand"]
                - key: kubernetes.io/arch
                  operator: In
                  values: ["amd64"]
              nodeClassRef:
                name: cloudforge-default
          limits:
            cpu: "100"
            memory: 200Gi
          disruption:
            consolidationPolicy: WhenEmptyOrUnderutilized
            consolidateAfter: 1m
        """
    )
    ec2nodeclass = _clean(
        """
        apiVersion: karpenter.k8s.aws/v1
        kind: EC2NodeClass
        metadata:
          name: cloudforge-default
        spec:
          amiFamily: AL2023
          role: ${NODE_ROLE_NAME}
          subnetSelectorTerms:
            - tags:
                karpenter.sh/discovery: ${CLUSTER_NAME}
          securityGroupSelectorTerms:
            - tags:
                karpenter.sh/discovery: ${CLUSTER_NAME}
          metadataOptions:
            httpEndpoint: disabled
            httpTokens: required
          tags:
            managed-by: cloudforge
        """.replace("${NODE_ROLE_NAME}", "${var.name_prefix}-eks-node").replace(
            "${CLUSTER_NAME}", "${var.cluster_name}"
        )
    )
    return {
        "infra/modules/compute/main.tf": main,
        "infra/modules/compute/variables.tf": variables,
        "infra/modules/compute/outputs.tf": outputs,
        "infra/modules/compute/versions.tf": _versions(True),
        "infra/modules/compute/karpenter/nodepool.yaml": nodepool,
        "infra/modules/compute/karpenter/ec2nodeclass.yaml": ec2nodeclass,
    }


def _data_module(config: CompilerConfig, data: DataServices) -> dict[str, str]:
    redis_count = 2 if config.environment == "prod" else 1
    main = _clean(
        f"""
        resource "aws_elasticache_subnet_group" "redis" {{
          count      = var.enable_redis ? 1 : 0
          name       = "${{var.name_prefix}}-redis"
          subnet_ids = var.isolated_subnet_ids
        }}

        resource "aws_elasticache_replication_group" "redis" {{
          count                      = var.enable_redis ? 1 : 0
          replication_group_id       = "${{var.name_prefix}}-redis"
          description                = "CloudForge {data.redis_engine} cache"
          engine                     = var.redis_engine
          engine_version             = var.redis_engine_version
          node_type                  = var.redis_node_type
          num_cache_clusters         = {redis_count}
          automatic_failover_enabled = true
          multi_az_enabled           = true
          at_rest_encryption_enabled = true
          transit_encryption_enabled = true
          kms_key_id                 = aws_kms_key.data.arn
          subnet_group_name          = aws_elasticache_subnet_group.redis[0].name
          security_group_ids         = [var.data_security_group_id]
        }}

        data "aws_caller_identity" "current" {{}}

        resource "aws_kms_key" "data" {{
          #checkov:skip=CKV2_AWS_64:KMS key policy is managed by the account security baseline
          description             = "${{var.name_prefix}} data encryption"
          deletion_window_in_days = 7
          enable_key_rotation     = true
          policy = jsonencode({{
            Version = "2012-10-17"
            Statement = [{{
              Effect    = "Allow"
              Principal = {{ AWS = "arn:aws:iam::${{data.aws_caller_identity.current.account_id}}:root" }}
              Action    = "kms:*"
              Resource  = "*"
            }}]
          }})
        }}

        resource "aws_iam_role" "rds_monitoring" {{
          name = "${{var.name_prefix}}-rds-monitoring"
          assume_role_policy = jsonencode({{
            Version = "2012-10-17"
            Statement = [{{
              Effect    = "Allow"
              Principal = {{ Service = "monitoring.rds.amazonaws.com" }}
              Action    = "sts:AssumeRole"
            }}]
          }})
        }}

        resource "aws_iam_role_policy_attachment" "rds_monitoring" {{
          role       = aws_iam_role.rds_monitoring.name
          policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
        }}

        resource "aws_db_subnet_group" "postgres" {{
          count      = var.enable_postgres ? 1 : 0
          name       = "${{var.name_prefix}}-postgres"
          subnet_ids = var.isolated_subnet_ids
        }}

        resource "aws_db_parameter_group" "postgres" {{
          count  = var.enable_postgres ? 1 : 0
          name   = "${{var.name_prefix}}-postgres"
          family = "postgres16"

          parameter {{
            name  = "rds.force_ssl"
            value = "1"
          }}

          parameter {{
            name  = "log_statement"
            value = "all"
          }}
        }}

        resource "aws_db_instance" "postgres" {{
          count                               = var.enable_postgres ? 1 : 0
          identifier                          = "${{var.name_prefix}}-postgres"
          engine                              = "postgres"
          engine_version                      = var.postgres_version
          instance_class                      = var.postgres_instance_class
          allocated_storage                   = 100
          max_allocated_storage               = 500
          storage_encrypted                   = true
          kms_key_id                          = aws_kms_key.data.arn
          multi_az                            = var.environment == "prod"
          publicly_accessible                 = false
          backup_retention_period             = 7
          deletion_protection                 = var.environment == "prod"
          auto_minor_version_upgrade          = true
          iam_database_authentication_enabled = true
          enabled_cloudwatch_logs_exports     = ["postgresql", "upgrade"]
          monitoring_interval                 = 60
          monitoring_role_arn                 = aws_iam_role.rds_monitoring.arn
          performance_insights_enabled        = true
          performance_insights_kms_key_id     = aws_kms_key.data.arn
          db_subnet_group_name                = aws_db_subnet_group.postgres[0].name
          parameter_group_name                = aws_db_parameter_group.postgres[0].name
          vpc_security_group_ids              = [var.data_security_group_id]
          username                            = var.postgres_username
          password                            = var.postgres_password
          apply_immediately                   = false
          copy_tags_to_snapshot               = true
          skip_final_snapshot                 = var.environment != "prod"
        }}

        resource "aws_docdb_subnet_group" "mongo" {{
          count      = var.enable_mongodb ? 1 : 0
          name       = "${{var.name_prefix}}-docdb"
          subnet_ids = var.isolated_subnet_ids
        }}

        resource "aws_docdb_cluster" "mongo" {{
          count                           = var.enable_mongodb ? 1 : 0
          cluster_identifier              = "${{var.name_prefix}}-docdb"
          engine                          = "docdb"
          master_username                 = var.mongo_username
          master_password                 = var.mongo_password
          db_subnet_group_name            = aws_docdb_subnet_group.mongo[0].name
          vpc_security_group_ids          = [var.data_security_group_id]
          storage_encrypted               = true
          kms_key_id                      = aws_kms_key.data.arn
          enabled_cloudwatch_logs_exports = ["audit", "profiler"]
          backup_retention_period         = 7
          deletion_protection             = var.environment == "prod"
          skip_final_snapshot             = var.environment != "prod"
        }}
        """
    )
    variables = _clean(
        """
        variable "name_prefix" {
          type = string
        }
        variable "environment" {
          type = string
        }
        variable "isolated_subnet_ids" {
          type = list(string)
        }
        variable "data_security_group_id" {
          type = string
        }
        variable "enable_redis" {
          type    = bool
          default = false
        }
        variable "redis_engine" {
          type    = string
          default = "redis"
        }
        variable "redis_engine_version" {
          type    = string
          default = "7.1"
        }
        variable "redis_node_type" {
          type    = string
          default = "cache.t4g.small"
        }
        variable "enable_postgres" {
          type    = bool
          default = false
        }
        variable "postgres_version" {
          type    = string
          default = "16.3"
        }
        variable "postgres_instance_class" {
          type    = string
          default = "db.t4g.medium"
        }
        variable "postgres_username" {
          type    = string
          default = "cloudforge"
        }
        variable "postgres_password" {
          type      = string
          sensitive = true
        }
        variable "enable_mongodb" {
          type    = bool
          default = false
        }
        variable "mongo_username" {
          type    = string
          default = "cloudforge"
        }
        variable "mongo_password" {
          type      = string
          sensitive = true
        }
        """
    )
    outputs = _clean(
        """
        output "redis_endpoint" {
          value = var.enable_redis ? aws_elasticache_replication_group.redis[0].primary_endpoint_address : null
        }
        output "postgres_endpoint" {
          value = var.enable_postgres ? aws_db_instance.postgres[0].address : null
        }
        output "mongodb_endpoint" {
          value = var.enable_mongodb ? aws_docdb_cluster.mongo[0].endpoint : null
        }
        """
    )
    return {
        "infra/modules/data/main.tf": main,
        "infra/modules/data/variables.tf": variables,
        "infra/modules/data/outputs.tf": outputs,
        "infra/modules/data/versions.tf": _VERSIONS,
    }


def _observability_module(config: CompilerConfig) -> dict[str, str]:
    main = _clean(
        """
        data "aws_caller_identity" "current" {}

        resource "aws_kms_key" "logs" {
          #checkov:skip=CKV2_AWS_64:KMS key policy is managed by the account security baseline
          description             = "${var.name_prefix} application logs"
          deletion_window_in_days = 7
          enable_key_rotation     = true
          policy = jsonencode({
            Version = "2012-10-17"
            Statement = [{
              Effect    = "Allow"
              Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
              Action    = "kms:*"
              Resource  = "*"
            }]
          })
        }

        resource "aws_cloudwatch_log_group" "app" {
          name              = "/aws/eks/${var.cluster_name}/application"
          retention_in_days = 365
          kms_key_id        = aws_kms_key.logs.arn
        }

        resource "aws_cloudwatch_metric_alarm" "cpu" {
          alarm_name          = "${var.name_prefix}-cpu-high"
          comparison_operator = "GreaterThanThreshold"
          evaluation_periods  = 3
          metric_name         = "node_cpu_utilization"
          namespace           = "ContainerInsights"
          period              = 60
          statistic           = "Average"
          threshold           = 80
          alarm_description   = "CloudForge EKS CPU saturation"
          treat_missing_data  = "notBreaching"
        }

        resource "aws_cloudwatch_dashboard" "this" {
          dashboard_name = "${var.name_prefix}-platform"
          dashboard_body = jsonencode({
            widgets = [{
              type   = "metric"
              x      = 0
              y      = 0
              width  = 24
              height = 6
              properties = {
                title   = "CloudForge platform CPU"
                metrics = [["ContainerInsights", "node_cpu_utilization"]]
                period  = 60
                stat    = "Average"
              }
            }]
          })
        }
        """
    )
    variables = _clean(
        """
        variable "name_prefix" {
          type = string
        }
        variable "cluster_name" {
          type = string
        }
        """
    )
    outputs = _clean(
        """
        output "dashboard_name" { value = aws_cloudwatch_dashboard.this.dashboard_name }
        output "log_group_name" { value = aws_cloudwatch_log_group.app.name }
        """
    )
    return {
        "infra/modules/observability/main.tf": main,
        "infra/modules/observability/variables.tf": variables,
        "infra/modules/observability/outputs.tf": outputs,
        "infra/modules/observability/versions.tf": _VERSIONS,
    }


def _environment_root(
    config: CompilerConfig, data: DataServices, calibration: CalibrationBounds | None
) -> dict[str, str]:
    env = config.environment
    hostname = config.hostname or "app.example.com"
    single_nat = "true" if env == "dev" else "false"
    node_sizes = '["m6i.large"]' if env != "prod" else '["m6i.xlarge"]'
    node_max = 10 if env != "prod" else 50
    backend = _clean(
        f"""
        # The bucket, region and lock table belong to your AWS account, so they are
        # passed to `terraform init -backend-config=...` by the CD workflow.
        # For a local check without an account: terraform init -backend=false
        terraform {{
          backend "s3" {{
            key     = "cloudforge/{env}/terraform.tfstate"
            encrypt = true
          }}
        }}
        """
    )
    main = _clean(
        f"""
        provider "aws" {{
          region = var.aws_region

          default_tags {{
            tags = {{
              Project     = "cloudforge"
              Environment = var.environment
              ManagedBy   = "cloudforge"
            }}
          }}
        }}

        module "network" {{
          source             = "../../modules/network"
          name_prefix        = var.name_prefix
          vpc_cidr           = var.vpc_cidr
          single_nat_gateway = {single_nat}
        }}

        module "edge" {{
          source            = "../../modules/edge"
          name_prefix       = var.name_prefix
          vpc_id            = module.network.vpc_id
          public_subnet_ids = module.network.public_subnet_ids
          certificate_arn   = var.certificate_arn
          hostname          = var.hostname
          container_port    = var.container_port
          health_path       = var.health_path
        }}

        module "compute" {{
          source              = "../../modules/compute"
          name_prefix         = var.name_prefix
          cluster_name        = var.cluster_name
          private_subnet_ids  = module.network.private_subnet_ids
          node_instance_types = {node_sizes}
          node_max_size       = {node_max}
        }}

        module "data" {{
          source                 = "../../modules/data"
          name_prefix            = var.name_prefix
          environment            = var.environment
          isolated_subnet_ids    = module.network.isolated_subnet_ids
          data_security_group_id = var.data_security_group_id
          enable_redis           = {str(data.redis).lower()}
          redis_engine           = "{data.redis_engine}"
          enable_postgres        = {str(data.postgres).lower()}
          enable_mongodb         = {str(data.mongodb).lower()}
          postgres_password      = var.postgres_password
          mongo_password         = var.mongo_password
        }}

        module "observability" {{
          source       = "../../modules/observability"
          name_prefix  = var.name_prefix
          cluster_name = module.compute.cluster_name
        }}
        """
    )
    variables = _clean(
        f"""
        variable "aws_region" {{
          type    = string
          default = "{config.aws_region}"
        }}
        variable "environment" {{
          type    = string
          default = "{env}"
        }}
        variable "name_prefix" {{
          type    = string
          default = "cloudforge-{env}"
        }}
        variable "vpc_cidr" {{
          type    = string
          default = "10.40.0.0/16"
        }}
        variable "cluster_name" {{
          type    = string
          default = "cloudforge-{env}"
        }}
        variable "hostname" {{
          type    = string
          default = "{hostname}"
        }}
        variable "certificate_arn" {{
          type    = string
          default = "arn:aws:acm:us-east-1:000000000000:certificate/placeholder"
        }}
        variable "container_port" {{
          type    = number
          default = {config.port}
        }}
        variable "health_path" {{
          type    = string
          default = "{config.health_path or '/healthz'}"
        }}
        variable "data_security_group_id" {{
          type    = string
          default = "sg-placeholder"
        }}
        variable "postgres_password" {{
          type      = string
          sensitive = true
          default   = ""
        }}
        variable "mongo_password" {{
          type      = string
          sensitive = true
          default   = ""
        }}
        """
    )
    tfvars = _clean(
        f"""
        aws_region     = "{config.aws_region}"
        environment    = "{env}"
        name_prefix    = "cloudforge-{env}"
        cluster_name   = "cloudforge-{env}"
        hostname       = "{hostname}"
        container_port = {config.port}
        health_path    = "{config.health_path or '/healthz'}"
        """
    )
    return {
        f"infra/environments/{env}/main.tf": main,
        f"infra/environments/{env}/variables.tf": variables,
        f"infra/environments/{env}/terraform.tfvars": tfvars,
        f"infra/environments/{env}/backend.tf": backend,
        f"infra/environments/{env}/versions.tf": _VERSIONS,
    }


def render_terraform(
    config: CompilerConfig,
    data: DataServices,
    calibration: CalibrationBounds | None,
    phase1: Phase1Artifacts | None = None,
) -> dict[str, str]:
    files: dict[str, str] = {}
    files.update(_network_module(config))
    files.update(_edge_module(config))
    files.update(_compute_module(config))
    files.update(_data_module(config, data))
    files.update(_observability_module(config))
    for environment in ("dev", "staging", "prod"):
        env_config = config.model_copy(update={"environment": environment})
        files.update(_environment_root(env_config, data, calibration))
    files["infra/tflint.hcl"] = _clean(
        """
        plugin "terraform" {
          enabled = true
          preset  = "recommended"
        }

        plugin "aws" {
          enabled = true
          version = "0.35.0"
          source  = "github.com/terraform-linters/tflint-ruleset-aws"
        }
        """
    )
    files["infra/checkov.yaml"] = _clean(
        """
        framework:
          - terraform
        quiet: true
        compact: true
        # Accepted exceptions are `checkov:skip` comments inside the resource they
        # refer to, each with its reason, so every Checkov run sees the same result.
        """
    )
    files["infra/README.md"] = _clean(
        f"""
        # CloudForge Terraform bundle

        Generated for `{config.app_name}` ({config.framework}, {config.support_tier}).

        - Environments: dev, staging, prod under `infra/environments/`.
        - Modules: network, edge, compute, data, observability.
        - Data toggles: redis={data.redis} engine={data.redis_engine}, postgres={data.postgres}, mongodb={data.mongodb}.
        - State is kept in S3. The CD workflow passes the bucket, region and lock
          table from repository variables; use `terraform init -backend=false` for
          static validation without an AWS account.
        - Pull requests are always checked. The plan is added once `AWS_ROLE_ARN`,
          `AWS_REGION` and `TF_STATE_BUCKET` are set as repository variables.
        - Nothing is created on merge. Start the `CloudForge CD` workflow by hand to
          apply; an EKS cluster and its NAT gateways are billed while they exist.
        - Karpenter NodePool/EC2NodeClass are standalone YAML under
          `infra/modules/compute/karpenter/`; they are not `kubernetes_manifest`
          resources so offline `terraform validate` works.
        - This bundle is statically validated, not provisioned by default CI.
        """
    )
    files["infra/iac-summary.json"] = json.dumps(
        {
            "app_name": config.app_name,
            "framework": config.framework,
            "support_tier": config.support_tier,
            "environment": config.environment,
            "aws_region": config.aws_region,
            "data_services": {
                "redis": data.redis,
                "redis_engine": data.redis_engine,
                "postgres": data.postgres,
                "mongodb": data.mongodb,
            },
            "calibration_available": bool(calibration and calibration.c_max_cpu_cores > 0),
            "note": "static validation only; no live 1M-RPS claim",
        },
        indent=2,
        sort_keys=True,
    ) + "\n"
    return files


__all__ = ["render_terraform"]
