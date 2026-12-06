"""Static assertions for the host DOCKER-USER guard script (no root required)."""

from __future__ import annotations

from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "aws" / "docker-user-guard.sh"
)


def _text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_guard_script_targets_the_required_ranges() -> None:
    text = _text()
    assert 'CHAIN="DOCKER-USER"' in text
    assert 'IPV4_METADATA="169.254.169.254/32"' in text
    assert 'IPV4_LINK_LOCAL="169.254.0.0/16"' in text
    assert 'IPV6_LINK_LOCAL="fe80::/10"' in text


def test_guard_script_inserts_at_position_one_before_any_return() -> None:
    text = _text()
    assert '-I DOCKER-USER 1 -d "$rule" -j DROP' in text
    # The guard must never append after Docker's RETURN.
    assert "-A DOCKER-USER" not in text


def test_guard_script_is_idempotent_and_supports_all_modes() -> None:
    text = _text()
    assert '-C DOCKER-USER -d "$rule" -j DROP' in text
    assert "apply)" in text
    assert "check)" in text
    assert "remove)" in text
    assert '-D DOCKER-USER -d "$rule" -j DROP' in text


def test_guard_script_fails_closed_when_ipv6_exists_but_ip6tables_is_missing() -> None:
    text = _text()
    assert "[ -e /proc/sys/net/ipv6 ]" in text
    assert "ip6tables is missing; refusing to continue" in text
    assert "IPv6 is disabled in the kernel; skipping ip6tables rules" in text
