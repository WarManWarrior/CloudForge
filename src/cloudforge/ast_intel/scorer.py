"""Pre-registered static resource-vector scoring formulas (Sprint 1 Layer 0)."""

from __future__ import annotations

from pathlib import Path

from cloudforge.ast_intel.js_analyzer import analyze_express_file
from cloudforge.ast_intel.python_analyzer import analyze_python_file
from cloudforge.contracts.models import FeatureTrace, RouteRecord

# Pre-registered static scoring weights (frozen prior to Sprint 1 k6 probing).
_CPU_BASE = 1.0
_CPU_LOOP_W = 1.5
_CPU_CRYPTO_W = 3.0
_CPU_SERIAL_W = 1.2
_CPU_DEPTH_W = 0.5
_CPU_SECONDS_SCALE = 0.0005

_MEM_BASE = 1.0
_MEM_ALLOC_W = 2.0
_MEM_READ_W = 1.5
_MEM_ORM_W = 2.0
_MEM_SERIAL_W = 0.5
_MEM_BYTE_SECONDS_SCALE = 1024.0


def compute_static_scores(
    trace: FeatureTrace, framework: str = "fastapi"
) -> tuple[float, float, float, float]:
    """Return (static_cpu_score, static_mem_score, w_cpu_static, w_mem_static)."""
    if framework == "express":
        cpu_score = (
            0.45
            + 0.75 * trace.loop_depth_weights
            + 3.0 * trace.crypto_calls
            + 0.6 * trace.sync_serialization_calls
            + 2.5 * trace.zero_fill_allocations
            + 0.25 * trace.call_graph_depth
        )
    else:
        cpu_score = (
            _CPU_BASE
            + _CPU_LOOP_W * trace.loop_depth_weights
            + _CPU_CRYPTO_W * trace.crypto_calls
            + _CPU_SERIAL_W * trace.sync_serialization_calls
            + _CPU_DEPTH_W * trace.call_graph_depth
        )
    mem_score = (
        _MEM_BASE
        + _MEM_ALLOC_W * trace.collection_allocations
        + _MEM_READ_W * trace.file_buffer_reads
        + _MEM_ORM_W * trace.orm_materializations
        + _MEM_SERIAL_W * trace.sync_serialization_calls
    )
    w_cpu_static = round(cpu_score * _CPU_SECONDS_SCALE, 8)
    w_mem_static = round(mem_score * _MEM_BYTE_SECONDS_SCALE, 4)
    return round(cpu_score, 6), round(mem_score, 6), w_cpu_static, w_mem_static


def analyze_repository(root: Path, framework_hint: str | None = None) -> list[RouteRecord]:
    """Extract and score all supported routes under `root`."""
    records: list[RouteRecord] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in {"node_modules", ".venv", "__pycache__", ".git"} for part in path.parts):
            continue
        if path.suffix == ".py" and framework_hint in (None, "fastapi", "flask"):
            records.extend(analyze_python_file(path, root))
        elif path.suffix in {".js", ".ts"} and framework_hint in (None, "express"):
            records.extend(analyze_express_file(path, root))
    return records
