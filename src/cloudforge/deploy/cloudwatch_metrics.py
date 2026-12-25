"""CloudWatch built-in metric reader for the ECS autoscaler.

Uses the deployment role to read 1-minute ``AWS/ECS`` utilisation metrics and,
when the deployment recorded ALB ARN suffixes, ``AWS/ApplicationELB`` request
counts. These are standard CloudWatch metrics: no Container Insights and no
custom metric charges are involved.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from cloudforge.autoscaler.scaler import ScalingError
from cloudforge.deploy.ecs_scaler import (
    AssumedRoleSession,
    redact_scaling_error,
)


@dataclass(frozen=True)
class ServiceMetrics:
    """One CloudWatch window for an ECS service.

    ``None`` means CloudWatch has no datapoint yet, which isn't the same as idle.
    """

    cpu_pct: float | None
    mem_pct: float | None
    rps: float | None = None


class CloudWatchMetricsReader:
    """Read per-service utilisation and (optional) ALB request rate."""

    def __init__(
        self,
        *,
        cluster: str,
        service: str,
        region: str,
        role_arn: str | None = None,
        external_id: str | None = None,
        alb_arn_suffix: str | None = None,
        target_group_arn_suffix: str | None = None,
        period_seconds: int = 60,
        lookback_seconds: int = 300,
        session: AssumedRoleSession | None = None,
        client: Any | None = None,
    ) -> None:
        self.cluster = cluster
        self.service = service
        self.region = region
        self.alb_arn_suffix = alb_arn_suffix
        self.target_group_arn_suffix = target_group_arn_suffix
        self.period_seconds = period_seconds
        self.lookback_seconds = lookback_seconds
        if client is None:
            if session is None:
                if not role_arn or not external_id:
                    raise ScalingError(
                        "CloudWatch metrics need the deployment role credentials."
                    )
                session = AssumedRoleSession(
                    role_arn=role_arn, external_id=external_id, region=region
                )
            client = session.client("cloudwatch")
        self._cloudwatch = client

    @property
    def alb_available(self) -> bool:
        return bool(self.alb_arn_suffix and self.target_group_arn_suffix)

    def _query(
        self, query_id: str, namespace: str, metric: str, stat: str, dimensions: dict[str, str]
    ) -> dict[str, Any]:
        return {
            "Id": query_id,
            "MetricStat": {
                "Metric": {
                    "Namespace": namespace,
                    "MetricName": metric,
                    "Dimensions": [
                        {"Name": name, "Value": value} for name, value in dimensions.items()
                    ],
                },
                "Period": self.period_seconds,
                "Stat": stat,
            },
            "ReturnData": True,
        }

    def _queries(self) -> list[dict[str, Any]]:
        service = {"ClusterName": self.cluster, "ServiceName": self.service}
        queries = [
            self._query("cpu", "AWS/ECS", "CPUUtilization", "Average", service),
            self._query("mem", "AWS/ECS", "MemoryUtilization", "Average", service),
        ]
        if self.alb_arn_suffix and self.target_group_arn_suffix:
            queries.append(
                self._query(
                    "rps",
                    "AWS/ApplicationELB",
                    "RequestCountPerTarget",
                    "Sum",
                    {
                        "LoadBalancer": self.alb_arn_suffix,
                        "TargetGroup": self.target_group_arn_suffix,
                    },
                )
            )
        return queries

    def read(self, now: datetime | None = None) -> ServiceMetrics:
        end = now or datetime.now(UTC)
        start = end - timedelta(seconds=self.lookback_seconds)
        try:
            response = self._cloudwatch.get_metric_data(
                MetricDataQueries=self._queries(),
                StartTime=start,
                EndTime=end,
                ScanBy="TimestampDescending",
            )
        except (ClientError, BotoCoreError) as exc:
            code = (
                exc.response.get("Error", {}).get("Code", "AccessDenied")
                if isinstance(exc, ClientError)
                else type(exc).__name__
            )
            raise ScalingError(
                redact_scaling_error(f"GetMetricData failed: {code}")
            ) from exc
        values = {
            str(result.get("Id")): (result.get("Values") or [])
            for result in response.get("MetricDataResults") or []
        }
        cpu = _latest(values.get("cpu"))
        mem = _latest(values.get("mem"))
        rps_series = values.get("rps") or []
        rps = (
            round(float(rps_series[0]) / self.period_seconds, 3)
            if rps_series
            else None
        )
        return ServiceMetrics(cpu_pct=cpu, mem_pct=mem, rps=rps)


def _latest(values: list[Any] | None) -> float | None:
    if not values:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


__all__ = ["CloudWatchMetricsReader", "ServiceMetrics"]
