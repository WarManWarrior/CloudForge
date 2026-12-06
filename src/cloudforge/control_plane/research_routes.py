"""Research-only routes, detached from the production control plane.

This module is the single composition point that is allowed to import research
code. It is included by ``create_app`` only when
``CLOUDFORGE_ENABLE_RESEARCH_UI`` is true. When the toggle is false the routes do
not exist and therefore return a clean ``404``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from cloudforge.control_plane.db import Database
from cloudforge.control_plane.models import (
    GateEvidenceOut,
    GateSummaryOut,
    SimulationOut,
    SimulationRequest,
)
from cloudforge.control_plane.security import (
    rate_limit,
    require_csrf,
    require_user,
    validate_gate,
)
from cloudforge.control_plane.settings import Settings
from cloudforge.control_plane.simulations import simulate_holt_series

UserDep = Annotated[dict[str, Any], Depends(require_user)]
CsrfDep = Annotated[None, Depends(require_csrf)]
SimulationRateLimitDep = Annotated[
    None,
    Depends(
        rate_limit(
            "simulation",
            "simulation_rate_limit",
            "simulation_rate_burst",
        )
    ),
]


def _is_admin(user: dict[str, Any]) -> bool:
    return user["role"] == "admin"


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def official_gate_summary(settings: Settings) -> GateSummaryOut:
    """Read the immutable Gate A-D evidence bundle for the research UI."""
    root = Path(settings.evidence_root)
    evidence_hashes: dict[str, str] = {}
    gate_a_path = root / "sprint1" / "LATEST.json"
    latest = _load_json(gate_a_path)
    active = latest.get("active") if latest else None
    gate_a = None
    if isinstance(active, dict):
        fallback = active.get("fallback") or {}
        gate_a = {
            "status": active.get("status", "unknown"),
            "attempt_id": active.get("attempt_id", "unknown"),
            "valid": bool(active.get("valid", False)),
            "passed": bool(active.get("passed", False)),
            "rho_cpu": active.get("rho_cpu", 0.0),
            "p_value_cpu": active.get("p_value_cpu", 1.0),
            "fallback": {
                "cpu": bool(fallback.get("cpu", False)),
                "memory": bool(fallback.get("memory", False)),
            },
        }
        evidence_hashes["gate_a"] = _file_sha256(gate_a_path)

    gate_b_run = root / "gate_b" / "run.json"
    gate_b_probe = root / "gate_b" / "probe_results.json"
    gate_b_scale = root / "gate_b" / "scale_event.json"
    gate_b_boot = root / "gate_b" / "boot_measurement.json"
    run_data = _load_json(gate_b_run)
    probe_data = _load_json(gate_b_probe)
    scale_data = _load_json(gate_b_scale)
    boot_data = _load_json(gate_b_boot)
    gate_b = None
    if run_data or probe_data:
        probe_data = probe_data or {}
        checks: dict[str, bool] = {
            "health": bool(probe_data.get("health", {}).get("ok")),
            "metrics": bool(probe_data.get("metrics", {}).get("ok")),
            "cloud_metadata_denied": bool(
                probe_data.get("metadata", {}).get("denied")
            ),
            "public_egress_denied": bool(probe_data.get("public", {}).get("denied")),
            "ipv6_link_local_denied": bool(
                probe_data.get("ipv6_link_local", {}).get("denied")
            ),
        }
        burst = probe_data.get("burst", {})
        checks["admission_429"] = int(burst.get("shed", 0)) > 0
        checks["controller_scaled"] = bool((scale_data or {}).get("scale_events"))
        checks["boot_ewma"] = bool((boot_data or {}).get("controller"))
        gate_b = {
            "passed": bool(checks) and all(checks.values()),
            "cluster": str((run_data or {}).get("cluster", "cloudforge-gateb")),
            "checks": checks,
        }
        if gate_b_run.exists():
            evidence_hashes["gate_b_run"] = _file_sha256(gate_b_run)
        if gate_b_probe.exists():
            evidence_hashes["gate_b_probes"] = _file_sha256(gate_b_probe)
        if gate_b_scale.exists():
            evidence_hashes["gate_b_scale"] = _file_sha256(gate_b_scale)
        if gate_b_boot.exists():
            evidence_hashes["gate_b_boot"] = _file_sha256(gate_b_boot)

    gate_c_path = root / "gate_c" / "full_480" / "statistical_summary.json"
    gate_c_data = _load_json(gate_c_path)
    gate_c = None
    if gate_c_data:
        gate_c = {
            "total_runs": int(gate_c_data.get("total_runs", 0)),
            "execution_mode": (gate_c_data.get("execution_modes") or ["unknown"])[0],
            "metric_source": (gate_c_data.get("metric_sources") or ["unknown"])[0],
            "pareto": gate_c_data.get("pareto", []),
            "per_cell": gate_c_data.get("per_cell", []),
        }
        evidence_hashes["gate_c_full_480"] = _file_sha256(gate_c_path)

    return GateSummaryOut(
        gate_a=gate_a,
        gate_b=gate_b,
        gate_c=gate_c,
        evidence_hashes=evidence_hashes,
    )


def create_research_router(settings: Settings, database: Database) -> APIRouter:
    """Build the research-only router (gate evidence and Holt simulation)."""
    router = APIRouter()

    def _project_or_404(project_id: str, user: dict[str, Any]) -> dict[str, Any]:
        project = database.get_project(
            project_id, user["id"], is_admin=_is_admin(user)
        )
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    @router.get(
        "/api/projects/{project_id}/gates/{gate}", response_model=GateEvidenceOut
    )
    def get_gate(
        project_id: str, gate: str, user: UserDep
    ) -> GateEvidenceOut:
        _project_or_404(project_id, user)
        try:
            normalized = validate_gate(gate)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        row = database.get_gate_evidence(
            project_id, normalized, user["id"], is_admin=_is_admin(user)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Gate evidence not found")
        return GateEvidenceOut(
            gate=row["gate"],
            content=row["content"],
            sha256=row["sha256"],
            execution_mode=row["execution_mode"],
            metric_source=row["metric_source"],
            created_at=row["created_at"],
        )

    @router.get("/api/gates/summary", response_model=GateSummaryOut)
    def gate_summary(user: UserDep) -> GateSummaryOut:
        # Official, read-only gate evidence is visible to authenticated users.
        return official_gate_summary(settings)

    @router.post("/api/simulations/holt", response_model=SimulationOut)
    def simulate(
        payload: SimulationRequest,
        user: UserDep,
        _: CsrfDep,
        __: SimulationRateLimitDep,
    ) -> SimulationOut:
        try:
            return simulate_holt_series(settings, payload)
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=503, detail="Gate C calibration artifacts unavailable"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return router


__all__ = ["create_research_router", "official_gate_summary"]
