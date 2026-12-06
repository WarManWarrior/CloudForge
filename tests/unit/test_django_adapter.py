"""Django adapter: static URLconf discovery, WSGI, and settings warnings."""

from __future__ import annotations

from pathlib import Path

from cloudforge.adapters.discovery import discover_django_urls
from cloudforge.adapters.python_web import django_warnings, django_wsgi_module
from cloudforge.adapters.registry import build_plan
from cloudforge.contracts.models import CompilerConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "repo_corpus" / "06_django_no_dockerfile"


def test_django_urlconf_discovery() -> None:
    routes = discover_django_urls(FIXTURE)
    assert ("/health", "health") in routes


def test_django_wsgi_module_and_build_plan() -> None:
    assert django_wsgi_module(FIXTURE) == "myproject.wsgi:application"
    config = CompilerConfig(app_name="django-test", framework="django", port=8000)
    plan = build_plan(config, FIXTURE)
    assert plan.template_name == "Dockerfile.django.j2"
    assert plan.prior_kind == "uniform_prior"
    assert plan.port == 8000
    assert "myproject.wsgi:application" in plan.context["cmd"]


def test_django_settings_are_warned_about_but_never_modified(tmp_path: Path) -> None:
    project = tmp_path / "myproject"
    project.mkdir()
    settings = project / "settings.py"
    original = (
        'SECRET_KEY = "hardcoded-corpus-secret"\n'
        'ALLOWED_HOSTS = ["example.com"]\n'
    )
    settings.write_text(original, encoding="utf-8")
    warnings = django_warnings(tmp_path)
    assert any("ALLOWED_HOSTS" in warning for warning in warnings)
    assert any("SECRET_KEY" in warning for warning in warnings)
    assert settings.read_text(encoding="utf-8") == original
