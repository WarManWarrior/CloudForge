"""Per-adapter semantic versions.

Adding Django, Spring Boot, Go, or Next.js bumps only that adapter's version. It
must not bump the global ``SCORER_VERSION`` or force Python/Express reprofiling.
"""

from __future__ import annotations

ADAPTER_VERSIONS: dict[str, str] = {
    "fastapi": "1.0.0",
    "flask": "1.0.0",
    "express": "1.0.0",
    "nestjs": "0.1.0",
    "fastify": "0.1.0",
    "django": "1.0.0",
    "spring-boot": "1.0.0",
    "go-http": "1.0.0",
    "nextjs": "1.0.0",
    "byod": "1.0.0",
    "paketo": "1.0.0",
}


def adapter_version(adapter_id: str) -> str:
    return ADAPTER_VERSIONS.get(adapter_id, "0")


__all__ = ["ADAPTER_VERSIONS", "adapter_version"]
