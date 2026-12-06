"""Capability adapter registry and build-plan contracts."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters import get_adapter, list_adapters
from cloudforge.adapters.registry import build_plan
from cloudforge.contracts.models import CompilerConfig


def test_registry_lists_the_expected_adapters() -> None:
    ids = {adapter.adapter_id for adapter in list_adapters()}
    assert {
        "fastapi",
        "flask",
        "express",
        "nestjs",
        "fastify",
        "django",
        "spring-boot",
        "go-http",
        "nextjs",
        "byod",
        "paketo",
    } <= ids


def test_each_framework_resolves_to_its_adapter() -> None:
    assert get_adapter("django").adapter_id == "django"
    assert get_adapter("spring").adapter_id == "spring-boot"
    assert get_adapter("go").adapter_id == "go-http"
    assert get_adapter("nextjs").adapter_id == "nextjs"
    assert get_adapter("byod").adapter_id == "byod"


def test_build_plans_choose_the_confirmed_strategies(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM alpine:3.20\n", encoding="utf-8")
    cases = {
        "fastapi": ("Dockerfile.python.j2", "native_template", "ast"),
        "express": ("Dockerfile.express.j2", "native_template", "ast"),
        "django": ("Dockerfile.django.j2", "native_template", "uniform_prior"),
        "spring": ("Dockerfile.spring.j2", "native_template", "uniform_prior"),
        "go": ("Dockerfile.go.j2", "native_template", "uniform_prior"),
        "nextjs": ("Dockerfile.nextjs.j2", "paketo", "uniform_prior"),
    }
    for framework, (template, strategy, prior) in cases.items():
        config = CompilerConfig(
            app_name="adapter-test",
            framework=framework,  # type: ignore[arg-type]
            entrypoint="app.js" if framework == "express" else "app:app",
        )
        plan = build_plan(config, tmp_path)
        assert plan.template_name == template
        assert plan.strategy == strategy
        assert plan.prior_kind == prior
        assert plan.adapter_id


def test_byod_build_plan_reads_the_user_dockerfile(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text(
        "FROM python:3.12-slim\nUSER root\n", encoding="utf-8"
    )
    config = CompilerConfig(
        app_name="byod-test", framework="byod", build_strategy="byod"
    )
    plan = build_plan(config, tmp_path)
    assert plan.strategy == "byod"
    assert plan.template_name is None
    assert "USER root" in (plan.dockerfile_text or "")
    assert plan.prior_kind == "uniform_prior"
