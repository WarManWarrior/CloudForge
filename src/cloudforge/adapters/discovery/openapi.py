"""Optional OpenAPI document discovery."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

_METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}


def discover_openapi_routes(root: Path) -> list[tuple[str, str, str]]:
    root = Path(root)
    for name in ("openapi.json", "swagger.json", "openapi.yaml", "openapi.yml"):
        path = root / name
        if not path.is_file():
            continue
        try:
            if path.suffix == ".json":
                document = json.loads(path.read_text(encoding="utf-8"))
            else:
                document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            continue
        paths = document.get("paths") if isinstance(document, dict) else None
        if not isinstance(paths, dict):
            continue
        found: list[tuple[str, str, str]] = []
        for route_path, operations in sorted(paths.items()):
            if not isinstance(operations, dict):
                continue
            for method, operation in operations.items():
                if method.lower() not in _METHODS:
                    continue
                handler = (
                    str(operation.get("operationId", "openapi_operation"))
                    if isinstance(operation, dict)
                    else "openapi_operation"
                )
                found.append((method.upper(), str(route_path), handler))
        return found
    return []


__all__ = ["discover_openapi_routes"]
