"""Resource sizing formulas for Stage 2 Phase 2 Kubernetes manifests."""

from __future__ import annotations

import math

from cloudforge.config import load_defaults
from cloudforge.contracts.models import CalibrationBounds, ResourceSpec

_MIB = 1024 * 1024
# The sandbox measures a few seconds of light traffic. A limit just above that
# peak gets the pod killed by its first larger request.
_MIN_MEMORY_REQUEST_MIB = 64
_MIN_MEMORY_LIMIT_MIB = 128


def compute_resource_spec(bounds: CalibrationBounds) -> ResourceSpec:
    """Compute Kubernetes resource requests/limits from Stage 3 calibration bounds.

    Enforces Shetty et al. CPU sizing (set requests.cpu = ceil(C_max,cpu * theta_safety) in
    millicores; leave limits.cpu unconstrained) and empirical memory formulas:
      requests.memory = ceil(M_idle + headroom_req * (M_peak - M_idle))
      limits.memory   = ceil(headroom_lim * M_peak)
    Headroom values come from config/defaults.yaml. Memory never goes below
    64Mi requested and 128Mi allowed.
    """
    headroom_req = load_defaults().calibration.memory_request_headroom
    headroom_lim = load_defaults().calibration.memory_limit_headroom
    cpu_millicores = max(1, math.ceil(bounds.c_max_cpu_cores * bounds.theta_safety * 1000.0))

    delta_peak = max(0, bounds.m_peak_bytes - bounds.m_idle_bytes)
    mem_req_bytes = math.ceil(bounds.m_idle_bytes + headroom_req * delta_peak)
    mem_lim_bytes = math.ceil(headroom_lim * bounds.m_peak_bytes)

    mem_req_mi = max(_MIN_MEMORY_REQUEST_MIB, math.ceil(mem_req_bytes / _MIB))
    mem_lim_mi = max(
        mem_req_mi, _MIN_MEMORY_LIMIT_MIB, math.ceil(mem_lim_bytes / _MIB)
    )

    return ResourceSpec(
        cpu_request=f"{cpu_millicores}m",
        memory_request=f"{mem_req_mi}Mi",
        memory_limit=f"{mem_lim_mi}Mi",
        cpu_limit=None,
    )
