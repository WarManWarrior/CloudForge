"""Conservative Spring Boot annotation discovery plus actuator health seed."""

from __future__ import annotations

import re
from pathlib import Path

_METHOD_MAPPING = re.compile(
    r"@(Get|Post|Put|Delete|Patch)Mapping\s*\(\s*(?:value\s*=\s*)?\"([^\"]+)\""
)
_REQUEST_MAPPING = re.compile(
    r"@RequestMapping\s*\(\s*(?:value\s*=\s*)?\"([^\"]+)\""
)
_METHOD_ATTR = re.compile(r"method\s*=\s*RequestMethod\.(GET|POST|PUT|DELETE|PATCH)")


def _normalize(raw: str) -> str:
    value = raw.strip()
    if not value.startswith("/"):
        value = f"/{value}"
    return re.sub(r"/+", "/", value) or "/"


def discover_spring_routes(root: Path) -> list[tuple[str, str, str]]:
    """Return ``(method, path, handler)`` triples from Java annotations."""
    root = Path(root)
    found: dict[tuple[str, str], str] = {}
    for source in sorted(root.rglob("*.java")):
        text = source.read_text(encoding="utf-8", errors="ignore")
        for match in _METHOD_MAPPING.finditer(text):
            method = match.group(1).upper()
            found[(method, _normalize(match.group(2)))] = source.stem
        for match in _REQUEST_MAPPING.finditer(text):
            tail = text[match.end() : match.end() + 200]
            method_match = _METHOD_ATTR.search(tail)
            method = method_match.group(1) if method_match else "GET"
            found[(method, _normalize(match.group(1)))] = source.stem

    manifests = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore")
        for pattern in ("pom.xml", "build.gradle", "build.gradle.kts")
        for path in root.rglob(pattern)
    )
    if "spring-boot-starter-actuator" in manifests:
        found[("GET", "/actuator/health")] = "actuator"

    return sorted((method, path, handler) for (method, path), handler in found.items())


__all__ = ["discover_spring_routes"]
