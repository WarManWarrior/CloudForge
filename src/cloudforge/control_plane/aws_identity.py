"""Resolve the AWS account that hosts this CloudForge instance.

Production deployments run on EC2 with an instance profile, so the host account
can be discovered once from STS instead of asking every end-user to type it.
The lookup fails closed: mock mode, missing credentials, or an invalid identity
simply return ``None``.
"""

from __future__ import annotations

import boto3

from cloudforge.control_plane.settings import Settings

_PLACEHOLDER = "123456789012"


class _Unset:
    pass


_UNSET = _Unset()
_cache: str | None | _Unset = _UNSET


def reset_host_aws_account_id_cache() -> None:
    """Test hook: forget the memoised STS lookup."""

    global _cache
    _cache = _UNSET


def resolve_host_aws_account_id(settings: Settings) -> str | None:
    """Return the host account once per process, or ``None`` when unavailable."""

    if settings.aws_verify_mode != "live":
        return None
    global _cache
    if not isinstance(_cache, _Unset):
        return _cache

    account: str | None = None
    try:
        identity = boto3.client("sts").get_caller_identity()
        candidate = str(identity.get("Account") or "")
        if (
            len(candidate) == 12
            and candidate.isascii()
            and candidate.isdigit()
            and candidate != _PLACEHOLDER
        ):
            account = candidate
    except Exception:  # noqa: BLE001 - missing credentials/IMDS must not break onboarding
        account = None
    _cache = account
    return account


__all__ = ["reset_host_aws_account_id_cache", "resolve_host_aws_account_id"]
