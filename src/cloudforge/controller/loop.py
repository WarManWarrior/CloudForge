"""In-cluster controller: per-pod metrics scraping, Holt, EWMA, admission, scaling."""

from __future__ import annotations

import json
import time
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from kubernetes import client
from kubernetes import config as kube_config

from cloudforge.auth import ADMISSION_TOKEN_HEADER
from cloudforge.autoscaler.ewma import update_boot_latency_ewma, update_capacity_ewma
from cloudforge.autoscaler.holt import step_holt_controller
from cloudforge.autoscaler.k8s_scaler import KubernetesReplicaScaler
from cloudforge.autoscaler.scaler import KubernetesBoundScaler
from cloudforge.config import load_defaults
from cloudforge.contracts.models import (
    AutoscalerConfig,
    PodObservation,
    RuntimeAutoscalerState,
    TelemetryWindow,
)
from cloudforge.controller.scrape import delta_counts, parse_metrics
from cloudforge.k8s.pods import list_ready_pods, utcnow, wait_for_new_pod_ready


@dataclass(frozen=True)
class ControllerConfig:
    namespace: str
    deployment: str
    label_selector: str
    interval_seconds: float = field(
        default_factory=lambda: load_defaults().holt.tau_seconds
    )
    n_min: int = field(default_factory=lambda: load_defaults().autoscaling.n_min)
    n_max: int = field(default_factory=lambda: load_defaults().autoscaling.n_max)
    theta_safety: float = field(
        default_factory=lambda: load_defaults().autoscaling.theta_safety
    )
    alpha: float = field(default_factory=lambda: load_defaults().holt.alpha)
    beta: float = field(default_factory=lambda: load_defaults().holt.beta)
    tau_seconds: float = field(
        default_factory=lambda: load_defaults().holt.tau_seconds
    )
    c_max_cpu_cores: float = 1.5
    c_max_mem_bytes: int = 268_435_456
    delta_t_boot_seconds: float = 10.0
    w_cpu_cal: dict[str, float] = field(default_factory=dict)
    w_mem_cal: dict[str, float] = field(default_factory=dict)
    admission_cpu_seconds_per_request: float = 0.02
    admission_service_time_seconds: float = field(
        default_factory=lambda: load_defaults().evaluation.service_time_seconds
    )
    admission_token: str = ""
    pod_port: int = 8000


class Controller:
    """Live control loop using direct pod-IP scraping and admission fan-out."""

    def __init__(
        self,
        config: ControllerConfig,
        *,
        core_api: client.CoreV1Api | None = None,
        apps_api: client.AppsV1Api | None = None,
    ) -> None:
        self.config = config
        if core_api is None or apps_api is None:
            try:
                kube_config.load_incluster_config()
            except Exception:
                kube_config.load_kube_config()
            core_api = core_api or client.CoreV1Api()
            apps_api = apps_api or client.AppsV1Api()
        self.core = core_api
        self.apps = apps_api
        self.scaler = KubernetesBoundScaler(
            KubernetesReplicaScaler(apps_v1_api=self.apps),
            namespace=self.config.namespace,
            deployment_name=self.config.deployment,
        )
        deployment = self.apps.read_namespaced_deployment(
            config.deployment, config.namespace
        )
        replicas = deployment.spec.replicas or config.n_min
        self.state = RuntimeAutoscalerState(
            delta_t_boot_seconds=config.delta_t_boot_seconds,
            c_max_cpu_cores=config.c_max_cpu_cores,
            c_max_mem_bytes=config.c_max_mem_bytes,
            current_replicas=replicas,
            last_scale_timestamp=0.0,
        )
        self.previous_counts: dict[str, dict[str, float]] = {}
        self.previous_usage: dict[str, float] = {}
        self.previous_time: float | None = None
        self.ticks = 0

    def _log(self, payload: dict[str, object]) -> None:
        print(json.dumps(payload, default=str), flush=True)

    def _scrape(self, ip: str) -> str | None:
        url = f"http://{ip}:{self.config.pod_port}/metrics"
        try:
            with urllib.request.urlopen(url, timeout=3.0) as response:
                return response.read().decode("utf-8")
        except Exception:
            return None

    def _post_admission(self, ip: str, *, boot_window_active: bool) -> None:
        url = f"http://{ip}:{self.config.pod_port}/internal/admission"
        payload = {
            "active_replicas": self.state.current_replicas,
            "c_max_cpu_cores": self.state.c_max_cpu_cores,
            "cpu_seconds_per_request": self.config.admission_cpu_seconds_per_request,
            "service_time_seconds": self.config.admission_service_time_seconds,
            "boot_window_active": boot_window_active,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "content-type": "application/json",
                ADMISSION_TOKEN_HEADER: self.config.admission_token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3.0):
                pass
        except Exception as exc:
            self._log({"event": "admission_post_failed", "ip": ip, "error": type(exc).__name__})

    def _fanout_admission(self, *, boot_window_active: bool) -> None:
        pods = list_ready_pods(
            self.core, self.config.namespace, self.config.label_selector
        )
        self._log(
            {
                "event": "admission_fanout",
                "boot": boot_window_active,
                "pods": [pod.ip for pod in pods],
            }
        )
        for pod in pods:
            self._post_admission(pod.ip, boot_window_active=boot_window_active)

    def _scale(self, desired: int) -> None:
        self.scaler.scale(desired)
        self.state = self.state.model_copy(
            update={
                "current_replicas": desired,
                "last_scale_timestamp": time.monotonic(),
            }
        )

    def tick(self) -> dict[str, object] | None:
        pods = list_ready_pods(
            self.core, self.config.namespace, self.config.label_selector
        )
        if not pods:
            self._log({"event": "no_ready_pods"})
            return None

        parsed = {}
        for pod in pods:
            text = self._scrape(pod.ip)
            if text is not None:
                parsed[pod.ip] = parse_metrics(text)
        if not parsed:
            self._log({"event": "scrape_failed", "pods": [pod.ip for pod in pods]})
            return None

        now = time.monotonic()
        dt = (
            now - self.previous_time
            if self.previous_time is not None
            else self.config.interval_seconds
        )
        dt = max(dt, 1e-6)

        rates: dict[str, float] = defaultdict(float)
        for ip, metrics in parsed.items():
            deltas = delta_counts(self.previous_counts.get(ip), metrics.route_counts)
            for route_id, delta in deltas.items():
                rates[route_id] += delta / dt

        observations: list[PodObservation] = []
        for ip, metrics in parsed.items():
            usage = float(metrics.gauges.get("cpu_usage_usec", 0.0))
            previous = self.previous_usage.get(ip)
            usage_delta = max(0.0, usage - previous) if previous is not None else 0.0
            cpu_cores = usage_delta / 1_000_000.0 / dt
            quota = float(
                metrics.gauges.get("cpu_quota_cores") or self.state.c_max_cpu_cores
            )
            memory = float(metrics.gauges.get("memory_working_set_bytes", 0.0))
            memory_limit = float(
                metrics.gauges.get("memory_limit_bytes") or self.state.c_max_mem_bytes
            )
            cpu_utilization = (
                min(0.94, max(0.0, cpu_cores / quota)) if quota > 0.0 else 0.0
            )
            memory_utilization = (
                min(0.94, max(0.0, memory / memory_limit))
                if memory_limit > 0.0
                else 0.0
            )
            observations.append(
                PodObservation(
                    pod_name=ip,
                    cpu_usage_cores=cpu_cores,
                    cpu_utilization=cpu_utilization,
                    mem_working_set_bytes=int(memory),
                    mem_utilization=memory_utilization,
                )
            )
            self.previous_usage[ip] = usage

        window = TelemetryWindow(
            window_start_ts=now,
            tau_seconds=dt,
            route_rates_rps=dict(rates),
        )
        state_before = self.state.model_copy()
        self.state, decision = step_holt_controller(
            self.state,
            window,
            self.config.w_cpu_cal,
            self.config.w_mem_cal,
            AutoscalerConfig(
                alpha=self.config.alpha,
                beta=self.config.beta,
                tau_seconds=self.config.tau_seconds,
                theta_safety=self.config.theta_safety,
                n_min=self.config.n_min,
                n_max=self.config.n_max,
            ),
            now_ts=now,
        )
        self.ticks += 1
        self._log(
            {
                "event": "decision",
                "tick": decision.tick,
                "rps": round(sum(rates.values()), 3),
                "l_hat_cpu": round(decision.l_hat_cpu, 6),
                "l_hat_mem": round(decision.l_hat_mem, 6),
                "binding": decision.binding_resource,
                "desired": decision.desired_replicas,
                "current": state_before.current_replicas,
                "action": decision.action,
            }
        )

        if decision.desired_replicas > state_before.current_replicas:
            scale_started: datetime = utcnow()
            self._scale(decision.desired_replicas)
            self._fanout_admission(boot_window_active=True)
            self._log(
                {
                    "event": "scale_up",
                    "from": state_before.current_replicas,
                    "to": decision.desired_replicas,
                }
            )
            boot = wait_for_new_pod_ready(
                self.core,
                self.config.namespace,
                self.config.label_selector,
                since=scale_started,
            )
            boot_before = self.state.delta_t_boot_seconds
            self.state = update_boot_latency_ewma(
                self.state, boot.seconds, gamma_boot=0.2
            )
            self._log(
                {
                    "event": "boot_ewma",
                    "pod": boot.pod_name,
                    "created_at": boot.created_at.isoformat(),
                    "ready_at": boot.ready_at.isoformat(),
                    "observed_seconds": round(boot.seconds, 3),
                    "before": round(boot_before, 3),
                    "after": round(self.state.delta_t_boot_seconds, 3),
                }
            )
            self._fanout_admission(boot_window_active=False)
        elif decision.desired_replicas < state_before.current_replicas:
            self._scale(decision.desired_replicas)
            self._fanout_admission(boot_window_active=False)

        if observations:
            capacity_before = (
                self.state.c_max_cpu_cores,
                self.state.c_max_mem_bytes,
            )
            self.state = update_capacity_ewma(
                self.state, observations, gamma_cap=0.1
            )
            self._log(
                {
                    "event": "capacity_ewma",
                    "before_cpu": round(capacity_before[0], 6),
                    "after_cpu": round(self.state.c_max_cpu_cores, 6),
                    "before_mem": capacity_before[1],
                    "after_mem": self.state.c_max_mem_bytes,
                    "observations": [
                        {
                            "pod": observation.pod_name,
                            "cpu_usage_cores": round(observation.cpu_usage_cores, 6),
                            "cpu_utilization": round(observation.cpu_utilization, 6),
                        }
                        for observation in observations
                    ],
                }
            )

        self.previous_counts = {
            ip: metrics.route_counts for ip, metrics in parsed.items()
        }
        self.previous_time = now
        return {
            "tick": decision.tick,
            "rps": sum(rates.values()),
            "desired": decision.desired_replicas,
            "action": decision.action,
            "c_max_cpu": self.state.c_max_cpu_cores,
            "delta_t_boot": self.state.delta_t_boot_seconds,
        }

    def run(self, *, ticks: int | None = None) -> None:
        completed = 0
        while ticks is None or completed < ticks:
            try:
                self.tick()
            except Exception as exc:
                self._log({"event": "tick_error", "error": type(exc).__name__})
            completed += 1
            if ticks is not None and completed >= ticks:
                break
            time.sleep(self.config.interval_seconds)
