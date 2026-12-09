"""AWS ECS replica actuator driven by assumed-role credentials."""

from __future__ import annotations

import re
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from cloudforge.autoscaler.scaler import ScalingError

_SESSION_NAME = "cloudforge-autoscaler"
_ACCESS_KEY_RE = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_SECRET_RE = re.compile(
    r"(?i)(aws_secret_access_key|aws_session_token|secret_access_key|session_token|password)"
    r"\s*[=:]\s*\S+"
)


def redact_scaling_error(message: str) -> str:
    """Strip credential-shaped values from an actuator error message."""

    redacted = _ACCESS_KEY_RE.sub("***REDACTED***", message)
    return _SECRET_RE.sub(r"\1=***REDACTED***", redacted)[:1200]


class AssumedRoleSession:
    """Assume the deployment role once and build regional AWS clients."""

    def __init__(
        self,
        *,
        role_arn: str,
        external_id: str,
        region: str,
        sts_client: Any | None = None,
    ) -> None:
        self.role_arn = role_arn
        self.external_id = external_id
        self.region = region
        self._sts_client = sts_client
        self._credentials: dict[str, str] | None = None

    def credentials(self) -> dict[str, str]:
        if self._credentials is None:
            try:
                sts = self._sts_client or boto3.client("sts", region_name=self.region)
                assumed = sts.assume_role(
                    RoleArn=self.role_arn,
                    RoleSessionName=_SESSION_NAME,
                    ExternalId=self.external_id,
                )
                self._credentials = assumed["Credentials"]
            except (ClientError, BotoCoreError, KeyError) as exc:
                code = (
                    exc.response.get("Error", {}).get("Code", "AccessDenied")
                    if isinstance(exc, ClientError)
                    else type(exc).__name__
                )
                raise ScalingError(
                    redact_scaling_error(f"AssumeRole failed: {code}")
                ) from exc
        return self._credentials

    def client(self, service: str) -> Any:
        credentials = self.credentials()
        return boto3.client(
            service,
            region_name=self.region,
            aws_access_key_id=credentials["AccessKeyId"],
            aws_secret_access_key=credentials["SecretAccessKey"],
            aws_session_token=credentials["SessionToken"],
        )


class EcsReplicaScaler:
    """Read and write an ECS service's task count with the deployment role."""

    def __init__(
        self,
        *,
        cluster: str,
        service: str,
        role_arn: str,
        external_id: str,
        region: str,
        session: AssumedRoleSession | None = None,
        ecs_client: Any | None = None,
    ) -> None:
        self.cluster = cluster
        self.service = service
        self._session = session or AssumedRoleSession(
            role_arn=role_arn, external_id=external_id, region=region
        )
        self._ecs = ecs_client

    def _client(self) -> Any:
        if self._ecs is None:
            self._ecs = self._session.client("ecs")
        return self._ecs

    def describe(self) -> tuple[int, int]:
        """Return the ECS service ``(desiredCount, runningCount)``."""

        try:
            response = self._client().describe_services(
                cluster=self.cluster, services=[self.service]
            )
        except (ClientError, BotoCoreError) as exc:
            raise ScalingError(
                redact_scaling_error(_error_message(exc, "DescribeServices"))
            ) from exc
        services = response.get("services") or []
        if not services:
            raise ScalingError(
                f"ECS service {self.service!r} was not found in cluster {self.cluster!r}."
            )
        service = services[0]
        return int(service.get("desiredCount", 0)), int(service.get("runningCount", 0))

    def current_replicas(self) -> int:
        desired, _ = self.describe()
        return desired

    def scale(self, replicas: int) -> None:
        try:
            self._client().update_service(
                cluster=self.cluster, service=self.service, desiredCount=replicas
            )
        except (ClientError, BotoCoreError) as exc:
            raise ScalingError(redact_scaling_error(_error_message(exc, "UpdateService"))) from exc


def _error_message(exc: Exception, operation: str) -> str:
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "AccessDenied")
        return f"{operation} failed: {code}"
    return f"{operation} failed: {type(exc).__name__}"


__all__ = ["AssumedRoleSession", "EcsReplicaScaler", "redact_scaling_error"]
