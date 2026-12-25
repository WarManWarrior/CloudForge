"""Background ECS autoscaler: Holt forecast plus EWMA adaptation per deployment.

The manager polls live deployments that have autoscaling enabled, reads
CloudWatch utilisation for the ECS service, runs the same Holt + first-binding
controller used by the Kubernetes Gate B loop, and writes the result through
``EcsReplicaScaler``. Every decision is persisted as a scaling event.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from cloudforge.autoscaler.ewma import update_boot_latency_ewma
from cloudforge.autoscaler.holt import step_holt_from_demand
from cloudforge.autoscaler.scaler import ScalingError
from cloudforge.contracts.models import (
    AutoscalerConfig,
    RuntimeAutoscalerState,
    ScalingDecision,
)
from cloudforge.control_plane.db import Database
from cloudforge.control_plane.settings import Settings
from cloudforge.deploy.cloudwatch_metrics import CloudWatchMetricsReader
from cloudforge.deploy.ecs_scaler import EcsReplicaScaler

logger = logging.getLogger(__name__)

_ACTION_MAP = {
    "scale_up": "scale_out",
    "scale_down": "scale_in",
    "hold": "hold",
    "warmup": "hold",
}
_MIN_FORECAST_CAPACITY = 1e-9


class EcsAutoscalerManager:
    """Single writer of ECS ``desiredCount`` for live deployments."""

    def __init__(
        self,
        database: Database,
        settings: Settings,
        *,
        scaler_factory: Callable[..., Any] | None = None,
        reader_factory: Callable[..., Any] | None = None,
        clock: Callable[[], float] = time.time,
        interval_seconds: int | None = None,
    ) -> None:
        self._db = database
        self._settings = settings
        self._scaler_factory = scaler_factory
        self._reader_factory = reader_factory
        self._clock = clock
        self.interval_seconds = interval_seconds or settings.ecs_autoscaler_interval_sec
        self._states: dict[str, RuntimeAutoscalerState] = {}
        self._scale_out_started: dict[str, float] = {}
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop())

    def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await asyncio.to_thread(self.run_all)
            except Exception:  # noqa: BLE001 - background loop must survive a tick
                logger.exception("ECS autoscaler tick failed")
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=float(self.interval_seconds)
                )
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                return

    # ------------------------------------------------------------------
    # Ticks
    # ------------------------------------------------------------------
    def run_all(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for deployment in self._db.list_live_autoscaled_deployments():
            try:
                event = self.run_tick(deployment["id"])
            except Exception:  # noqa: BLE001 - one deployment must not stop the rest
                logger.exception(
                    "ECS autoscaler tick failed",
                    extra={"deployment_id": deployment.get("id")},
                )
                continue
            if event is not None:
                events.append(event)
        return events

    def run_tick(self, deployment_id: str) -> dict[str, Any] | None:
        deployment = self._db.get_deployment(deployment_id, "", is_admin=True)
        if not self._is_monitored(deployment):
            if deployment is None or deployment.get("status") in {
                "destroyed",
                "destroying",
            }:
                self._db.delete_deployment_autoscaler_state(deployment_id)
            self._forget(deployment_id)
            return None

        account = self._db.get_aws_account(
            deployment["aws_account_id"], deployment["owner_id"]
        )
        outputs = _json_object(deployment.get("outputs_json"))
        cluster = outputs.get("ecs_cluster_name")
        service = outputs.get("ecs_service_name")
        if (
            account is None
            or not account.get("role_arn")
            or not account.get("external_id")
            or not cluster
            or not service
        ):
            return self._record_error(
                deployment,
                "Deployment has no assumed role or ECS service outputs; autoscaling skipped.",
            )

        try:
            scaler = self._build_scaler(deployment, account, cluster, service)
            current, running = scaler.describe()
            metrics = self._build_reader(
                deployment,
                account,
                cluster,
                service,
                outputs,
            ).read()
        except ScalingError as exc:
            return self._record_error(deployment, str(exc))

        if metrics.cpu_pct is None or metrics.mem_pct is None:
            # No datapoint isn't zero load. Treating it as zero would scale in a
            # service that is busy or has only just started.
            return self._record_event(
                deployment,
                current=current,
                desired=current,
                metrics=metrics,
                forecast=None,
                action="hold",
                reason="CloudWatch has no recent CPU and memory data yet; keeping the task count.",
            )

        now = self._clock()
        state = self._with_task_limits(
            self._state(deployment, current, now), deployment
        )
        task_cpu_cores = float(deployment["cpu"]) / 1024.0
        task_mem_bytes = int(deployment["memory"]) * 1024 * 1024
        tasks = max(running, 1)
        l_cpu_obs = task_cpu_cores * (metrics.cpu_pct / 100.0) * tasks
        l_mem_obs = task_mem_bytes * (metrics.mem_pct / 100.0) * tasks

        started = self._scale_out_started.get(deployment_id)
        if started is not None and running >= current:
            state = update_boot_latency_ewma(
                state, max(0.0, now - started), self._config(deployment).gamma_boot
            )
            self._scale_out_started.pop(deployment_id, None)

        state, decision = step_holt_from_demand(
            state, l_cpu_obs, l_mem_obs, self._config(deployment), now_ts=now
        )
        target = max(
            int(deployment["min_tasks"]),
            min(int(deployment["max_tasks"]), decision.desired_replicas),
        )
        action = _ACTION_MAP.get(decision.action, "hold")
        if action == "scale_out" and target <= current:
            action = "hold"
        if action == "scale_in" and target >= current:
            action = "hold"
        if action != "hold" and target != current:
            try:
                scaler.scale(target)
            except ScalingError as exc:
                action = "error"
                target = current
                self._states[deployment_id] = state
                self._persist_state(deployment_id, state)
                return self._record_event(
                    deployment,
                    current=current,
                    desired=current,
                    metrics=metrics,
                    forecast=self._forecast_pct(decision, state),
                    action="error",
                    reason=str(exc),
                )
            if action == "scale_out":
                self._scale_out_started[deployment_id] = now

        self._states[deployment_id] = state
        self._persist_state(deployment_id, state)
        return self._record_event(
            deployment,
            current=current,
            desired=target,
            metrics=metrics,
            forecast=self._forecast_pct(decision, state),
            action=action,
            reason=(
                f"Holt {decision.action} on {decision.binding_resource}: "
                f"CPU {metrics.cpu_pct:.1f}%, memory {metrics.mem_pct:.1f}%, "
                f"RPS {metrics.rps if metrics.rps is not None else 'n/a'}, "
                f"bounds {deployment['min_tasks']}-{deployment['max_tasks']}"
            ),
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _is_monitored(deployment: dict[str, Any] | None) -> bool:
        return bool(
            deployment
            and deployment.get("status") == "live"
            and deployment.get("mode") == "live"
            and deployment.get("autoscaling_enabled")
        )

    def _forget(self, deployment_id: str) -> None:
        self._states.pop(deployment_id, None)
        self._scale_out_started.pop(deployment_id, None)

    def _config(self, deployment: dict[str, Any]) -> AutoscalerConfig:
        return AutoscalerConfig(
            tau_seconds=float(self.interval_seconds),
            n_min=int(deployment["min_tasks"]),
            n_max=int(deployment["max_tasks"]),
        )

    def _state(
        self, deployment: dict[str, Any], current: int, now: float
    ) -> RuntimeAutoscalerState:
        state = self._states.get(deployment["id"])
        if state is None:
            restored = self._load_state(deployment["id"])
            if restored is not None:
                return restored.model_copy(
                    update={"current_replicas": max(1, current)}
                )
            calibration = self._calibration(deployment)
            return RuntimeAutoscalerState(
                tick=0,
                l_cpu=0.0,
                b_cpu=0.0,
                l_mem=0.0,
                b_mem=0.0,
                delta_t_boot_seconds=calibration.get(
                    "delta_t_boot_seconds", float(max(30, self.interval_seconds))
                ),
                c_max_cpu_cores=calibration.get(
                    "c_max_cpu_cores", float(deployment["cpu"]) / 1024.0
                ),
                c_max_mem_bytes=int(
                    calibration.get(
                        "c_max_mem_bytes", int(deployment["memory"]) * 1024 * 1024
                    )
                ),
                current_replicas=max(1, current),
                last_scale_timestamp=now,
            )
        return state.model_copy(update={"current_replicas": max(1, current)})

    def _with_task_limits(
        self, state: RuntimeAutoscalerState, deployment: dict[str, Any]
    ) -> RuntimeAutoscalerState:
        """Cap measured capacity at what one Fargate task actually has.

        Calibration runs on a full core. Assuming a smaller task can do the same
        work would ask for too few tasks, however busy they are.
        """

        task_cpu = float(deployment["cpu"]) / 1024.0
        measured = self._calibration(deployment).get("c_max_cpu_cores", task_cpu)
        return state.model_copy(
            update={
                "c_max_cpu_cores": min(measured, task_cpu),
                "c_max_mem_bytes": int(deployment["memory"]) * 1024 * 1024,
            }
        )

    def _load_state(self, deployment_id: str) -> RuntimeAutoscalerState | None:
        row = self._db.get_deployment_autoscaler_state(deployment_id)
        if row is None:
            return None
        try:
            return RuntimeAutoscalerState(
                tick=int(row["tick"]),
                l_cpu=float(row["l_cpu"]),
                b_cpu=float(row["b_cpu"]),
                l_mem=float(row["l_mem"]),
                b_mem=float(row["b_mem"]),
                delta_t_boot_seconds=float(row["delta_t_boot_seconds"]),
                c_max_cpu_cores=float(row["c_max_cpu_cores"]),
                c_max_mem_bytes=int(row["c_max_mem_bytes"]),
                current_replicas=max(1, int(row["current_replicas"])),
                last_scale_timestamp=float(row["last_scale_timestamp"]),
            )
        except (KeyError, TypeError, ValueError):
            # A corrupt row must not stop autoscaling; rebuild from calibration.
            return None

    def _persist_state(
        self, deployment_id: str, state: RuntimeAutoscalerState
    ) -> None:
        self._db.upsert_deployment_autoscaler_state(
            deployment_id,
            tick=state.tick,
            l_cpu=state.l_cpu,
            b_cpu=state.b_cpu,
            l_mem=state.l_mem,
            b_mem=state.b_mem,
            delta_t_boot_seconds=state.delta_t_boot_seconds,
            c_max_cpu_cores=state.c_max_cpu_cores,
            c_max_mem_bytes=state.c_max_mem_bytes,
            current_replicas=state.current_replicas,
            last_scale_timestamp=state.last_scale_timestamp,
        )

    def _calibration(self, deployment: dict[str, Any]) -> dict[str, float]:
        """Stage 3b capacities when the project has a completed run report."""

        try:
            runs = self._db.list_project_runs(
                deployment["project_id"],
                deployment["owner_id"],
                is_admin=True,
                limit=5,
            )
            calibration: dict[str, Any] = {}
            for run in runs:
                # A newer failed or simulated run doesn't undo a real measurement.
                report = self._db.get_route_report(
                    run["id"], deployment["owner_id"], is_admin=True
                )
                calibration = (report or {}).get("calibration") or {}
                if calibration.get("c_max_cpu_cores"):
                    break
        except Exception:  # noqa: BLE001 - calibration is advisory only
            return {}
        values: dict[str, float] = {}
        for key in ("c_max_cpu_cores", "c_max_mem_bytes", "delta_t_boot_seconds"):
            raw = calibration.get(key)
            try:
                numeric = float(raw)
            except (TypeError, ValueError):
                continue
            if numeric > 0.0:
                values[key] = numeric
        return values

    @staticmethod
    def _forecast_pct(
        decision: ScalingDecision, state: RuntimeAutoscalerState
    ) -> float:
        cpu_ratio = decision.l_hat_cpu / max(state.c_max_cpu_cores, _MIN_FORECAST_CAPACITY)
        mem_ratio = decision.l_hat_mem / max(
            float(state.c_max_mem_bytes), _MIN_FORECAST_CAPACITY
        )
        return round(max(cpu_ratio, mem_ratio) * 100.0, 2)

    def _build_scaler(
        self,
        deployment: dict[str, Any],
        account: dict[str, Any],
        cluster: str,
        service: str,
    ) -> Any:
        if self._scaler_factory is not None:
            return self._scaler_factory(deployment, account, cluster, service)
        return EcsReplicaScaler(
            cluster=cluster,
            service=service,
            role_arn=account["role_arn"],
            external_id=account["external_id"],
            region=deployment["region"],
        )

    def _build_reader(
        self,
        deployment: dict[str, Any],
        account: dict[str, Any],
        cluster: str,
        service: str,
        outputs: dict[str, Any],
    ) -> Any:
        if self._reader_factory is not None:
            return self._reader_factory(
                deployment, account, cluster, service, outputs
            )
        return CloudWatchMetricsReader(
            cluster=cluster,
            service=service,
            region=deployment["region"],
            role_arn=account["role_arn"],
            external_id=account["external_id"],
            alb_arn_suffix=outputs.get("alb_arn_suffix"),
            target_group_arn_suffix=outputs.get("target_group_arn_suffix"),
        )

    def _record_error(
        self, deployment: dict[str, Any], message: str
    ) -> dict[str, Any]:
        current = int(deployment.get("desired_count", 1))
        return self._record_event(
            deployment,
            current=current,
            desired=current,
            metrics=None,
            forecast=None,
            action="error",
            reason=message,
        )

    def _record_event(
        self,
        deployment: dict[str, Any],
        *,
        current: int,
        desired: int,
        metrics: Any | None,
        forecast: float | None,
        action: str,
        reason: str,
    ) -> dict[str, Any]:
        return self._db.add_scaling_event(
            deployment["id"],
            observed_cpu_pct=_rounded(metrics.cpu_pct if metrics else None),
            observed_mem_pct=_rounded(metrics.mem_pct if metrics else None),
            observed_rps=None if metrics is None else metrics.rps,
            forecast_load=forecast,
            previous_tasks=current,
            desired_tasks=desired,
            action=action,
            reason=reason[:1000],
        )


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _json_object(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


__all__ = ["EcsAutoscalerManager"]
