"""Static tier/manager/backing-service classification for the fixed corpus."""

from __future__ import annotations

from pathlib import Path

import yaml

from cloudforge.onboarding import classify_repository

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS = REPO_ROOT / "tests" / "fixtures" / "repo_corpus"
MANIFEST = yaml.safe_load((CORPUS / "manifest.yaml").read_text(encoding="utf-8"))


def _fixture(fixture_id: str) -> dict:
    return next(item for item in MANIFEST["fixtures"] if item["id"] == fixture_id)


def test_corpus_classification_matches_manifest() -> None:
    for fixture in MANIFEST["fixtures"]:
        path = CORPUS / fixture["path"]
        profile = classify_repository(path)
        assert profile.support_tier == fixture["expected_tier"], fixture["id"]
        assert profile.manager == fixture["expected_manager"], fixture["id"]
        assert profile.port == fixture["expected_port"], fixture["id"]
        assert profile.health_path == fixture["expected_health_path"], fixture["id"]
        assert [service.name for service in profile.backing_services] == fixture[
            "expected_backing_services"
        ], fixture["id"]
        if fixture["expected_outcome"] == "requires_builder_or_dockerfile":
            assert profile.diagnostic_code == "requires_builder_or_dockerfile"
        if fixture["expected_outcome"] == "inert_blocked":
            assert profile.diagnostic_code == "blocked_unsafe"
            assert profile.blocked_reasons
        if fixture["expected_outcome"] == "phase1_validation_only":
            assert profile.byod_dockerfile is True
            assert profile.diagnostic_code == "phase1_validation_only"


def test_native_managers_and_native_addons() -> None:
    uv = classify_repository(CORPUS / "03_python_uv")
    assert uv.manager == "uv"
    pnpm = classify_repository(CORPUS / "04_typescript_pnpm_native")
    assert pnpm.manager == "pnpm"
    assert pnpm.typescript_build is True
    assert pnpm.runtime_entrypoint == "dist/server.js"
    assert "bcrypt" in pnpm.native_addons


def test_static_spa_is_phase1_only() -> None:
    profile = classify_repository(CORPUS / "05_vite_react_spa")
    assert profile.support_tier == "tier3_phase1_only"
    assert profile.diagnostic_code == "phase1_only"


def test_builder_required_stacks_are_honest() -> None:
    for fixture_id, framework in (
        ("06_django_no_dockerfile", "django"),
        ("07_spring_boot_no_dockerfile", "spring"),
        ("08_go_http_no_dockerfile", "go"),
        ("09_nextjs_ssr", "nextjs"),
    ):
        profile = classify_repository(CORPUS / fixture_id)
        assert profile.framework == framework
        assert profile.support_tier == "tier2_universal"
        assert profile.diagnostic_code == "requires_builder_or_dockerfile"
        assert profile.supported is False


def test_malicious_fixture_is_blocked_without_execution() -> None:
    profile = classify_repository(CORPUS / "12_malicious_escape")
    assert profile.diagnostic_code == "blocked_unsafe"
    assert profile.blocked_reasons
    assert any("# syntax=" in reason for reason in profile.blocked_reasons)
    assert _fixture("12_malicious_escape")["execution"] == "never"


def test_postgres_and_redis_backing_services_detected() -> None:
    postgres = classify_repository(CORPUS / "10_postgres_dependent")
    assert [service.name for service in postgres.backing_services] == ["postgres"]
    redis = classify_repository(CORPUS / "04_typescript_pnpm_native")
    assert [service.name for service in redis.backing_services] == ["redis"]
    mongo = classify_repository(CORPUS / "09_nextjs_ssr")
    assert [service.name for service in mongo.backing_services] == ["mongodb"]
