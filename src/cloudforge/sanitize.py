"""Validation and safe-serialization helpers for Stage 2 artifact synthesis.

All values that reach a rendered Dockerfile, CI workflow, or Kubernetes
manifest are validated here before rendering. Templates additionally serialize
string scalars with Jinja's ``tojson`` filter, so even a missed validation can
never inject a new YAML key or Dockerfile instruction.
"""

from __future__ import annotations

import re

_DNS_LABEL_RE = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_IMAGE_REPO_RE = re.compile(r"^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$")
_IMAGE_TAG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
_PYTHON_ENTRYPOINT_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)
_EXPRESS_ENTRYPOINT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:js|cjs|mjs)$")

_SECRET_NAME_HINTS = (
    "SECRET",
    "PASSWORD",
    "TOKEN",
    "KEY",
    "CREDENTIAL",
    "PRIVATE",
)


def _reject_control_characters(value: str, field: str) -> None:
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError(f"{field} must not contain control characters or newlines")


def validate_dns_label(value: str, field: str = "name", *, max_length: int = 63) -> str:
    """Validate a Kubernetes DNS-1123 label (metadata name, namespace, Secret)."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    if len(value) > max_length:
        raise ValueError(f"{field} must be at most {max_length} characters")
    _reject_control_characters(value, field)
    if not _DNS_LABEL_RE.match(value):
        raise ValueError(
            f"{field} must be a lowercase DNS-1123 label "
            "(alphanumeric or '-', starting and ending alphanumeric)"
        )
    return value


def validate_env_key(value: str) -> str:
    """Validate a POSIX-style environment variable name."""
    if not isinstance(value, str) or not value:
        raise ValueError("env key must be a non-empty string")
    _reject_control_characters(value, "env key")
    if not _ENV_KEY_RE.match(value):
        raise ValueError(
            f"invalid env key {value!r}; expected ^[A-Za-z_][A-Za-z0-9_]*$"
        )
    return value


def validate_env_keys(values: list[str]) -> list[str]:
    """Validate every env key and reject duplicates."""
    seen: set[str] = set()
    validated: list[str] = []
    for value in values:
        key = validate_env_key(value)
        if key in seen:
            raise ValueError(f"duplicate env key {key!r}")
        seen.add(key)
        validated.append(key)
    return validated


def validate_probe_path(value: str) -> str:
    """Validate an HTTP probe path: absolute, no traversal, no controls."""
    if not isinstance(value, str) or not value.startswith("/"):
        raise ValueError("probe_path must be an absolute path starting with '/'")
    if len(value) > 2048:
        raise ValueError("probe_path is too long")
    _reject_control_characters(value, "probe_path")
    if any(ch.isspace() for ch in value):
        raise ValueError("probe_path must not contain whitespace")
    if ".." in value.split("/"):
        raise ValueError("probe_path must not contain '..' path segments")
    if "\\" in value or '"' in value or "'" in value:
        raise ValueError("probe_path must not contain quotes or backslashes")
    return value


def validate_image_repo(value: str) -> str:
    """Validate a lowercase OCI repository name (registry host optional)."""
    if not isinstance(value, str) or not value:
        raise ValueError("image_repo must be a non-empty string")
    _reject_control_characters(value, "image_repo")
    if len(value) > 255 or not _IMAGE_REPO_RE.match(value):
        raise ValueError(f"invalid image_repo {value!r}")
    return value


def validate_image_tag(value: str) -> str:
    """Validate a Docker image tag."""
    if not isinstance(value, str) or not value:
        raise ValueError("image_tag must be a non-empty string")
    _reject_control_characters(value, "image_tag")
    if not _IMAGE_TAG_RE.match(value):
        raise ValueError(f"invalid image_tag {value!r}")
    return value


def validate_entrypoint(value: str, framework: str) -> str:
    """Validate a framework-specific container entrypoint."""
    if not isinstance(value, str) or not value:
        raise ValueError("entrypoint must be a non-empty string")
    _reject_control_characters(value, "entrypoint")
    if len(value) > 255:
        raise ValueError("entrypoint is too long")
    if ".." in value or value.startswith("/") or " " in value:
        raise ValueError("entrypoint must be a relative module/script reference")
    pattern = _EXPRESS_ENTRYPOINT_RE if framework == "express" else _PYTHON_ENTRYPOINT_RE
    if not pattern.match(value):
        expected = (
            "a relative .js/.cjs/.mjs path"
            if framework == "express"
            else "module:attribute (e.g. app:app)"
        )
        raise ValueError(f"invalid {framework} entrypoint {value!r}; expected {expected}")
    return value


def validate_port(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("port must be an integer")
    if not 1 <= value <= 65535:
        raise ValueError("port must be between 1 and 65535")
    return value


def validate_replicas(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("replicas must be an integer")
    if not 0 <= value <= 10_000:
        raise ValueError("replicas must be between 0 and 10000")
    return value


def image_reference(repo: str, tag: str) -> str:
    """Return a validated ``repo:tag`` reference."""
    return f"{validate_image_repo(repo)}:{validate_image_tag(tag)}"


def is_secret_like(key: str) -> bool:
    """Name-pattern heuristic approved for secret/config env classification."""
    upper = key.upper()
    return any(hint in upper for hint in _SECRET_NAME_HINTS)


def classify_env_keys(
    keys: list[str],
    *,
    explicit_secret_keys: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Split validated env keys into (config_keys, secret_keys).

    An explicit ``secret_keys`` override wins over the name-pattern heuristic.
    """
    validated = validate_env_keys(keys)
    explicit = {validate_env_key(key) for key in (explicit_secret_keys or [])}
    config_keys: list[str] = []
    secret_keys: list[str] = []
    for key in validated:
        if key in explicit or is_secret_like(key):
            secret_keys.append(key)
        else:
            config_keys.append(key)
    return config_keys, secret_keys


def build_env_entries(
    keys: list[str],
    *,
    explicit_secret_keys: list[str] | None = None,
) -> list[dict[str, str | bool]]:
    """Ordered env entries with a stable secret/config marker for the template."""
    validated = validate_env_keys(keys)
    explicit = {validate_env_key(key) for key in (explicit_secret_keys or [])}
    return [
        {"name": key, "secret": key in explicit or is_secret_like(key)}
        for key in validated
    ]
