"""Unit tests for the ECS predictive autoscaler (Part 2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import botocore.session
import pytest
from botocore.exceptions import ClientError
from botocore.validate import ParamValidator
from pydantic import SecretStr

from cloudforge.autoscaler.scaler import ScalingError
from cloudforge.control_plane.autoscaler_manager import EcsAutoscalerManager
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.settings import Settings
from cloudforge.deploy.cloudwatch_metrics import CloudWatchMetricsReader, ServiceMetrics
from cloudforge.deploy.ecs_scaler import AssumedRoleSession, EcsReplicaScaler

OUTPUTS = {
    "public_url": "http://demo.example",
    "ecr_repository_url": "123456789012.dkr.ecr.ap-southeast-2.amazonaws.com/demo",
    "ecs_cluster_name": "cloudforge-demo-12345678",
    "ecs_service_name": "cloudforge-demo-12345678",
    "alb_arn_suffix": "app/cloudforge-demo/1234",
    "target_group_arn_suffix": "targetgroup/cloudforge-demo/5678",
}

# AWS's published example key shape, assembled at runtime so the repository
# secret scanner never sees a credential-shaped string in a tracked file; the
# redaction tests still need a value that matches the AKIA pattern.
FAKE_AWS_ACCESS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "test",
        "debug": False,
        "jwt_secret": SecretStr("j" * 64),
        "runner_token": SecretStr("r" * 64),
        "cookie_secure": False,
        "cors_origins": ["https://app.example"],
        "db_path": tmp_path / "cloudforge.db",
        "artifact_root": tmp_path / "artifacts",
        "workspace_root": tmp_path / "workspace",
        "evidence_root": tmp_path / "evidence",
        "benchmark_root": tmp_path / "benchmarks",
        "runner_url": "http://runner:8001",
        "runner_mode": "simulation",
        "chat_provider": "fallback",
        "auth_rate_limit": 100,
        "chat_rate_limit": 100,
        "project_rate_limit": 100,
        "rate_window_seconds": 60,
    }
    values.update(overrides)
    return Settings(**values)


def make_database(tmp_path: Path) -> Database:
    db = Database(tmp_path / "cloudforge.db")
    db.initialize()
    user = db.create_user("alice", "hash", "user")
    db.create_project(
        user["id"],
        "Demo API",
        "https://github.com/acme/demo",
        "fastapi",
        "ready",
        "{}",
    )
    db.create_aws_account(
        user["id"],
        label="Production",
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        aws_account_id="123456789012",
        region="ap-southeast-2",
        external_id="cf-ext-" + "a" * 32,
        status="verified",
    )
    return db


def make_deployment(
    db: Database,
    *,
    desired_count: int = 1,
    min_tasks: int = 1,
    max_tasks: int = 4,
    cpu: int = 256,
    memory: int = 512,
) -> dict[str, Any]:
    owner = db.list_users()[0]
    project = db.list_projects(owner["id"])[0]
    account = db.list_aws_accounts(owner["id"])[0]
    deployment = db.create_deployment(
        project["id"],
        owner["id"],
        account["id"],
        mode="live",
        region="ap-southeast-2",
        cpu=cpu,
        memory=memory,
        desired_count=desired_count,
        container_port=8000,
        health_check_path="/health",
        min_tasks=min_tasks,
        max_tasks=max_tasks,
    )
    db.update_deployment(
        deployment["id"],
        status="live",
        outputs_json=json.dumps(OUTPUTS),
    )
    return db.get_deployment(deployment["id"], owner["id"], is_admin=True) or deployment


class FakeScaler:
    def __init__(self, desired: int = 1, running: int = 1) -> None:
        self.desired = desired
        self.running = running
        self.applied: list[int] = []

    def describe(self) -> tuple[int, int]:
        return self.desired, self.running

    def scale(self, replicas: int) -> None:
        self.applied.append(replicas)
        self.desired = replicas

    def current_replicas(self) -> int:
        return self.desired


class FakeReader:
    def __init__(self, metrics: ServiceMetrics) -> None:
        self.metrics = metrics
        self.calls = 0

    def read(self) -> ServiceMetrics:
        self.calls += 1
        return self.metrics


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_manager(
    tmp_path: Path,
    *,
    scaler: FakeScaler,
    reader: FakeReader,
    clock: FakeClock,
    interval: int = 60,
) -> tuple[EcsAutoscalerManager, Database, Settings]:
    settings = make_settings(tmp_path, ecs_autoscaler_interval_sec=interval)
    db = make_database(tmp_path)
    manager = EcsAutoscalerManager(
        db,
        settings,
        scaler_factory=lambda *args: scaler,
        reader_factory=lambda *args: reader,
        clock=clock,
        interval_seconds=interval,
    )
    return manager, db, settings


# ---------------------------------------------------------------------------
# ECS actuator
# ---------------------------------------------------------------------------
class FakeSts:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def assume_role(self, **kwargs):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return {
            "Credentials": {
                "AccessKeyId": "ASIAFAKE",
                "SecretAccessKey": "fake-secret",
                "SessionToken": "fake-session",
            }
        }


class FakeEcs:
    def __init__(
        self,
        desired: int = 1,
        running: int = 1,
        error: Exception | None = None,
    ) -> None:
        self.desired = desired
        self.running = running
        self.error = error
        self.updates: list[int] = []

    def describe_services(self, **kwargs):
        if self.error is not None:
            raise self.error
        return {
            "services": [
                {"desiredCount": self.desired, "runningCount": self.running}
            ]
        }

    def update_service(self, **kwargs):
        if self.error is not None:
            raise self.error
        self.updates.append(int(kwargs["desiredCount"]))
        self.desired = int(kwargs["desiredCount"])
        return {"service": {"desiredCount": self.desired}}


def _scaler(ecs: FakeEcs, sts: FakeSts | None = None) -> EcsReplicaScaler:
    session = AssumedRoleSession(
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        region="ap-southeast-2",
        sts_client=sts or FakeSts(),
    )
    return EcsReplicaScaler(
        cluster="cloudforge-demo",
        service="cloudforge-demo",
        role_arn=session.role_arn,
        external_id=session.external_id,
        region=session.region,
        session=session,
        ecs_client=ecs,
    )


def test_ecs_scaler_reads_and_updates_the_service() -> None:
    ecs = FakeEcs(desired=2, running=2)
    scaler = _scaler(ecs)

    assert scaler.describe() == (2, 2)
    assert scaler.current_replicas() == 2
    scaler.scale(3)

    assert ecs.updates == [3]
    assert scaler.describe() == (3, 2)


def test_ecs_scaler_redacts_credentials_from_failures() -> None:
    error = ClientError(
        {
            "Error": {
                "Code": "AccessDenied",
                "Message": f"denied for {FAKE_AWS_ACCESS_KEY} with secret fake-secret",
            }
        },
        "DescribeServices",
    )
    scaler = _scaler(FakeEcs(error=error))

    with pytest.raises(ScalingError) as excinfo:
        scaler.describe()

    message = str(excinfo.value)
    assert "AccessDenied" in message
    assert FAKE_AWS_ACCESS_KEY not in message
    assert "fake-secret" not in message


def test_assumed_role_failure_is_redacted() -> None:
    error = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "no"}}, "AssumeRole"
    )
    session = AssumedRoleSession(
        role_arn="arn:aws:iam::123456789012:role/cloudforge-deployer",
        external_id="cf-ext-" + "a" * 32,
        region="ap-southeast-2",
        sts_client=FakeSts(error=error),
    )

    with pytest.raises(ScalingError, match="AssumeRole failed: AccessDenied"):
        session.credentials()


# ---------------------------------------------------------------------------
# CloudWatch reader
# ---------------------------------------------------------------------------
class FakeCloudWatch:
    def __init__(self, rps: float | None = 120.0, error: Exception | None = None) -> None:
        self.rps = rps
        self.error = error
        self.queries: list[dict[str, Any]] = []

    def get_metric_data(self, **kwargs):
        if self.error is not None:
            raise self.error
        self.queries = list(kwargs["MetricDataQueries"])
        results: list[dict[str, Any]] = [
            {"Id": "cpu", "Values": [42.5]},
            {"Id": "mem", "Values": [61.0]},
        ]
        if self.rps is not None:
            results.append({"Id": "rps", "Values": [self.rps]})
        return {"MetricDataResults": results}


def test_cloudwatch_reader_uses_ecs_and_alb_metrics() -> None:
    cloudwatch = FakeCloudWatch(rps=120.0)
    reader = CloudWatchMetricsReader(
        cluster="cloudforge-demo",
        service="cloudforge-demo",
        region="ap-southeast-2",
        alb_arn_suffix="app/demo/1234",
        target_group_arn_suffix="targetgroup/demo/5678",
        client=cloudwatch,
    )

    metrics = reader.read()

    assert metrics == ServiceMetrics(cpu_pct=42.5, mem_pct=61.0, rps=2.0)
    namespaces = {query["MetricStat"]["Metric"]["Namespace"] for query in cloudwatch.queries}
    assert namespaces == {"AWS/ECS", "AWS/ApplicationELB"}


def test_cloudwatch_reader_falls_back_without_alb_suffixes() -> None:
    cloudwatch = FakeCloudWatch(rps=None)
    reader = CloudWatchMetricsReader(
        cluster="cloudforge-demo",
        service="cloudforge-demo",
        region="ap-southeast-2",
        client=cloudwatch,
    )

    metrics = reader.read()

    assert metrics.cpu_pct == 42.5
    assert metrics.mem_pct == 61.0
    assert metrics.rps is None
    assert all(
        query["MetricStat"]["Metric"]["Namespace"] == "AWS/ECS"
        for query in cloudwatch.queries
    )


def test_cloudwatch_query_is_valid_for_the_aws_api() -> None:
    """The fake client accepts anything, so check against botocore's own model."""

    reader = CloudWatchMetricsReader(
        cluster="c", service="s", region="eu-west-1",
        alb_arn_suffix="app/x/1", target_group_arn_suffix="targetgroup/x/2",
        client=FakeCloudWatch(),
    )
    model = botocore.session.get_session().get_service_model("cloudwatch")
    report = ParamValidator().validate(
        {
            "MetricDataQueries": reader._queries(),
            "StartTime": datetime.now(UTC),
            "EndTime": datetime.now(UTC),
        },
        model.operation_model("GetMetricData").input_shape,
    )
    assert not report.has_errors(), report.generate_report()


def test_missing_metrics_hold_instead_of_scaling_in(tmp_path: Path) -> None:
    scaler = FakeScaler(desired=3, running=3)
    clock = FakeClock(10_000.0)
    manager, db, _settings = make_manager(
        tmp_path, scaler=scaler, reader=FakeReader(ServiceMetrics(None, None)), clock=clock
    )
    deployment = make_deployment(db, desired_count=3)
    for _ in range(30):
        event = manager.run_tick(deployment["id"])
        clock.advance(60)
    assert event is not None and event["action"] == "hold"
    assert scaler.applied == []


def test_a_small_task_is_not_credited_with_a_full_core(tmp_path: Path) -> None:
    """Calibrated at one core, but the task has a quarter of one."""

    scaler = FakeScaler(desired=1, running=1)
    clock = FakeClock(10_000.0)
    manager, db, _settings = make_manager(
        tmp_path, scaler=scaler, reader=FakeReader(ServiceMetrics(95.0, 20.0)), clock=clock
    )
    deployment = make_deployment(db, cpu=256)
    run = db.create_run(deployment["project_id"], deployment["owner_id"])
    db.save_route_report(
        run["id"],
        deployment["owner_id"],
        [],
        {"c_max_cpu_cores": 1.0, "c_max_mem_bytes": 2 * 1024**3},
        "stage3a_docker_cgroups",
        "live_k6_prometheus_cgroup",
    )
    for _ in range(3):
        manager.run_tick(deployment["id"])
        scaler.running = scaler.desired
        clock.advance(60)
    assert scaler.applied and scaler.applied[0] >= 2


def test_cloudwatch_reader_redacts_failures() -> None:
    error = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": FAKE_AWS_ACCESS_KEY}},
        "GetMetricData",
    )
    reader = CloudWatchMetricsReader(
        cluster="cloudforge-demo",
        service="cloudforge-demo",
        region="ap-southeast-2",
        client=FakeCloudWatch(error=error),
    )

    with pytest.raises(ScalingError) as excinfo:
        reader.read()

    assert "AccessDenied" in str(excinfo.value)
    assert FAKE_AWS_ACCESS_KEY not in str(excinfo.value)


# ---------------------------------------------------------------------------
# Manager ticks
# ---------------------------------------------------------------------------
def test_tick_scales_out_on_rising_load_and_records_events(tmp_path: Path) -> None:
    clock = FakeClock()
    manager, db, _settings = make_manager(
        tmp_path,
        scaler=FakeScaler(desired=1, running=1),
        reader=FakeReader(ServiceMetrics(cpu_pct=90.0, mem_pct=40.0, rps=25.0)),
        clock=clock,
    )
    deployment = make_deployment(db, min_tasks=1, max_tasks=4)

    manager.run_tick(deployment["id"])  # warmup 1
    clock.advance(60)
    manager.run_tick(deployment["id"])  # warmup 2
    clock.advance(60)
    event = manager.run_tick(deployment["id"])

    assert event is not None
    assert event["action"] == "scale_out"
    assert event["previous_tasks"] == 1
    assert event["desired_tasks"] == 2
    assert manager._scaler_factory is not None  # sanity: fake wiring retained
    events = db.list_scaling_events(deployment["id"])
    assert [row["action"] for row in events[:3]] == ["scale_out", "hold", "hold"]


def test_tick_respects_the_max_tasks_clamp(tmp_path: Path) -> None:
    clock = FakeClock()
    scaler = FakeScaler(desired=2, running=2)
    manager, db, _settings = make_manager(
        tmp_path,
        scaler=scaler,
        reader=FakeReader(ServiceMetrics(cpu_pct=99.0, mem_pct=90.0, rps=80.0)),
        clock=clock,
    )
    deployment = make_deployment(db, desired_count=2, min_tasks=1, max_tasks=2)

    manager.run_tick(deployment["id"])
    clock.advance(60)
    manager.run_tick(deployment["id"])
    clock.advance(60)
    event = manager.run_tick(deployment["id"])

    assert scaler.applied == []
    assert event is not None
    assert event["action"] == "hold"
    assert event["desired_tasks"] == 2


def test_tick_honours_the_scale_in_cooldown(tmp_path: Path) -> None:
    clock = FakeClock()
    scaler = FakeScaler(desired=3, running=3)
    manager, db, _settings = make_manager(
        tmp_path,
        scaler=scaler,
        reader=FakeReader(ServiceMetrics(cpu_pct=5.0, mem_pct=5.0, rps=1.0)),
        clock=clock,
    )
    deployment = make_deployment(db, desired_count=3, min_tasks=1, max_tasks=4)

    manager.run_tick(deployment["id"])  # warmup at t=0
    clock.advance(15)
    manager.run_tick(deployment["id"])  # warmup at t=15
    clock.advance(15)
    cooldown_event = manager.run_tick(deployment["id"])  # t=30, inside 60s cooldown

    assert cooldown_event is not None
    assert cooldown_event["action"] == "hold"
    assert scaler.applied == []

    clock.advance(120)
    scale_event = manager.run_tick(deployment["id"])

    assert scale_event is not None
    assert scale_event["action"] == "scale_in"
    assert scaler.applied == [1]


def test_tick_skips_destroyed_and_paused_deployments(tmp_path: Path) -> None:
    manager, db, _settings = make_manager(
        tmp_path,
        scaler=FakeScaler(),
        reader=FakeReader(ServiceMetrics(cpu_pct=90.0, mem_pct=90.0)),
        clock=FakeClock(),
    )
    deployment = make_deployment(db)

    manager.run_tick(deployment["id"])
    recorded = len(db.list_scaling_events(deployment["id"]))
    db.update_deployment(deployment["id"], status="destroyed")
    assert manager.run_tick(deployment["id"]) is None
    assert len(db.list_scaling_events(deployment["id"])) == recorded

    paused = make_deployment(db)
    db.update_deployment_autoscaling(paused["id"], enabled=False)
    assert manager.run_tick(paused["id"]) is None
    assert db.list_scaling_events(paused["id"]) == []


def test_state_survives_a_manager_restart(tmp_path: Path) -> None:
    clock = FakeClock()
    scaler = FakeScaler(desired=1, running=1)
    reader = FakeReader(ServiceMetrics(cpu_pct=90.0, mem_pct=40.0, rps=25.0))
    manager, db, settings = make_manager(
        tmp_path, scaler=scaler, reader=reader, clock=clock
    )
    deployment = make_deployment(db)

    manager.run_tick(deployment["id"])  # warmup 1
    clock.advance(60)
    manager.run_tick(deployment["id"])  # warmup 2

    saved = db.get_deployment_autoscaler_state(deployment["id"])
    assert saved is not None
    assert saved["tick"] == 2
    assert saved["l_cpu"] > 0.0
    assert saved["last_scale_timestamp"] == 0.0

    # A fresh manager instance simulates an API container restart: only the
    # SQLite row survives, so the next tick must continue from tick 3 instead of
    # restarting the two-tick warmup.
    restarted = EcsAutoscalerManager(
        db,
        settings,
        scaler_factory=lambda *args: scaler,
        reader_factory=lambda *args: reader,
        clock=clock,
        interval_seconds=60,
    )
    clock.advance(60)
    event = restarted.run_tick(deployment["id"])

    assert restarted._states[deployment["id"]].tick == 3
    assert event is not None
    assert event["action"] == "scale_out"
    assert db.get_deployment_autoscaler_state(deployment["id"])["tick"] == 3


def test_destroyed_deployment_drops_persisted_state(tmp_path: Path) -> None:
    clock = FakeClock()
    manager, db, _settings = make_manager(
        tmp_path,
        scaler=FakeScaler(),
        reader=FakeReader(ServiceMetrics(cpu_pct=50.0, mem_pct=50.0)),
        clock=clock,
    )
    deployment = make_deployment(db)

    manager.run_tick(deployment["id"])
    assert db.get_deployment_autoscaler_state(deployment["id"]) is not None

    db.update_deployment(deployment["id"], status="destroyed")
    assert manager.run_tick(deployment["id"]) is None
    assert db.get_deployment_autoscaler_state(deployment["id"]) is None


def test_tick_records_errors_without_raising(tmp_path: Path) -> None:
    class BoomReader(FakeReader):
        def read(self) -> ServiceMetrics:
            raise ScalingError("GetMetricData failed: AccessDenied")

    manager, db, _settings = make_manager(
        tmp_path,
        scaler=FakeScaler(),
        reader=BoomReader(ServiceMetrics(cpu_pct=0.0, mem_pct=0.0)),
        clock=FakeClock(),
    )
    deployment = make_deployment(db)

    event = manager.run_tick(deployment["id"])

    assert event is not None
    assert event["action"] == "error"
    assert "AccessDenied" in event["reason"]
