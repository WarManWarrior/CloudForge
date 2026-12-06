"""BYOD Hadolint hard-block policy: only the approved categories fail."""

from __future__ import annotations

from pathlib import Path

from cloudforge.compiler.hadolint_policy import byod_validation_report, hard_block_reasons


def _context(tmp_path: Path, dockerignore: str = ".env\n.env.*\n.envrc\n.git\n") -> Path:
    (tmp_path / ".dockerignore").write_text(dockerignore, encoding="utf-8")
    return tmp_path


def test_hard_blocks_syntax_remote_add_and_secret(tmp_path: Path) -> None:
    context = _context(tmp_path)
    text = (
        "# syntax=docker/dockerfile:1.7\n"
        "FROM alpine:3.20\n"
        "ADD https://example.com/tool /tool\n"
        "ENV API_TOKEN=supersecretvalue\n"
    )
    reasons = hard_block_reasons(text, context)
    assert any("# syntax=" in reason for reason in reasons)
    assert any("ADD" in reason for reason in reasons)
    assert any("secret-like" in reason for reason in reasons)


def test_missing_dockerignore_coverage_is_hard_block(tmp_path: Path) -> None:
    reasons = hard_block_reasons("FROM alpine:3.20\n", tmp_path)
    assert any(".dockerignore" in reason for reason in reasons)


def test_style_rules_are_not_hard_blocks(tmp_path: Path) -> None:
    context = _context(tmp_path)
    reasons = hard_block_reasons(
        "FROM python:3.12-slim\nRUN apt-get update && apt-get install -y curl\n",
        context,
    )
    assert reasons == []
    report = byod_validation_report(reasons=[], warnings=["DL3008 pin versions in apt-get"])
    assert "DL3008" in report
    assert "hard blocks before any build" in report
