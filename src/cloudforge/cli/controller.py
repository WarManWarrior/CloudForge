"""In-cluster controller entrypoint."""

from __future__ import annotations

import json
import os
from pathlib import Path

from cloudforge.config import load_defaults
from cloudforge.controller.loop import Controller, ControllerConfig


def load_config() -> ControllerConfig:
    defaults = load_defaults()
    calibration_path = Path(os.getenv("CF_CALIBRATION_PATH", "/etc/cloudforge/calibration.json"))
    calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
    return ControllerConfig(
        namespace=os.getenv("CF_NAMESPACE", "cloudforge-gateb"),
        deployment=os.getenv("CF_DEPLOYMENT", "gateb-fastapi"),
        label_selector=os.getenv("CF_LABEL_SELECTOR", "app=gateb-fastapi"),
        interval_seconds=float(
            os.getenv("CF_INTERVAL_SECONDS", str(defaults.holt.tau_seconds))
        ),
        n_min=int(os.getenv("CF_N_MIN", str(defaults.autoscaling.n_min))),
        n_max=int(os.getenv("CF_N_MAX", str(defaults.autoscaling.n_max))),
        theta_safety=float(
            os.getenv("CF_THETA_SAFETY", str(defaults.autoscaling.theta_safety))
        ),
        c_max_cpu_cores=float(
            os.getenv("CF_C_MAX_CPU", str(calibration["c_max_cpu_cores"]))
        ),
        c_max_mem_bytes=int(
            os.getenv("CF_C_MAX_MEM_BYTES", str(calibration["c_max_mem_bytes"]))
        ),
        delta_t_boot_seconds=float(
            os.getenv("CF_DELTA_T_BOOT", str(calibration["delta_t_boot_seconds"]))
        ),
        w_cpu_cal=dict(calibration["w_cpu_cal"]),
        w_mem_cal=dict(calibration["w_mem_cal"]),
        admission_cpu_seconds_per_request=float(
            os.getenv("CF_ADMISSION_CPU_SECONDS", "0.02")
        ),
        admission_service_time_seconds=float(
            os.getenv(
                "CF_ADMISSION_SERVICE_TIME",
                str(defaults.evaluation.service_time_seconds),
            )
        ),
        admission_token=os.getenv("CF_ADMISSION_TOKEN", ""),
        pod_port=int(os.getenv("CF_POD_PORT", "8000")),
    )


def main() -> int:
    ticks_raw = os.getenv("CF_TICKS", "").strip()
    ticks = int(ticks_raw) if ticks_raw else None
    Controller(load_config()).run(ticks=ticks)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
