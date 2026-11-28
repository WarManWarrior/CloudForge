"""Resource sizing formulas for Stage 2 Phase 2 Kubernetes manifests."""

from __future__ import annotations

import math

from cloudforge.contracts.models import CalibrationBounds, ResourceSpec

_MIB = 1024 * 1024


def compute_resource_spec(bounds: CalibrationBounds) -> ResourceSpec:
    """Compute Kubernetes resource requests/limits from Stage 3 calibration bounds.

    Enforces Shetty et al. CPU sizing (set requests.cpu = ceil(C_max,cpu * theta_safety) in
    millicores; leave limits.cpu unconstrained) and empirical memory formulas:
      requests.memory = ceil(M_idle + 1.15 * (M_peak - M_idle))
      limits.memory   = ceil(1.30 * M_peak)
    """
    cpu_millicores = max(1, math.ceil(bounds.c_max_cpu_cores * bounds.theta_safety * 1000.0))

    delta_peak = max(0, bounds.m_peak_bytes - bounds.m_idle_bytes)
    mem_req_bytes = math.ceil(bounds.m_idle_bytes + 1.15 * delta_peak)
    mem_lim_bytes = math.ceil(1.30 * bounds.m_peak_bytes)

    mem_req_mi = max(1, math.ceil(mem_req_bytes / _MIB))
    mem_lim_mi = max(mem_req_mi, math.ceil(mem_lim_bytes / _MIB))

    return ResourceSpec(
        cpu_request=f"{cpu_millicores}m",
        memory_request=f"{mem_req_mi}Mi",
        memory_limit=f"{mem_lim_mi}Mi",
        cpu_limit=None,
    )
