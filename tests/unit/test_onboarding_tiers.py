"""Static tier/manager/backing-service classification for the fixed corpus."""

from __future__ import annotations

import json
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


def test_adapter_supported_stacks_are_ready() -> None:
    expectations = {
        "06_django_no_dockerfile": ("django", "django", "native_template"),
        "07_spring_boot_no_dockerfile": ("spring", "spring-boot", "native_template"),
        "08_go_http_no_dockerfile": ("go", "go-http", "native_template"),
        "09_nextjs_ssr": ("nextjs", "nextjs", "paketo"),
    }
    for fixture_id, (framework, adapter_id, strategy) in expectations.items():
        profile = classify_repository(CORPUS / fixture_id)
        assert profile.framework == framework
        assert profile.support_tier == "tier2_universal"
        assert profile.diagnostic_code in {"ready", "requires_selection"}
        assert profile.supported is True
        assert profile.adapter_id == adapter_id
        assert profile.build_strategy == strategy
        assert profile.prior_kind == "uniform_prior"
        assert profile.discovery_source in {
            "tree_sitter_partial",
            "framework_introspection",
            "framework_filesystem",
        }


def test_nestjs_and_fastify_are_detected_as_partial_adapters(tmp_path: Path) -> None:
    nest = tmp_path / "nest"
    nest.mkdir()
    (nest / "package.json").write_text(
        json.dumps({"dependencies": {"@nestjs/core": "^11.0.0"}}), encoding="utf-8"
    )
    profile = classify_repository(nest)
    assert profile.framework == "nestjs"
    assert profile.adapter_id == "nestjs"
    assert profile.prior_kind == "uniform_prior"
    assert profile.supported is True

    fastify = tmp_path / "fastify"
    fastify.mkdir()
    (fastify / "package.json").write_text(
        json.dumps({"dependencies": {"fastify": "^5.0.0"}}), encoding="utf-8"
    )
    profile = classify_repository(fastify)
    assert profile.framework == "fastify"
    assert profile.adapter_id == "fastify"
    assert profile.prior_kind == "uniform_prior"


def test_byod_root_only_requires_acknowledgment_but_is_not_auto_relaxed() -> None:
    profile = classify_repository(CORPUS / "11_byod_root_only")
    assert profile.diagnostic_code == "byod_buildable"
    assert profile.supported is True
    assert profile.requires_relaxed_security_ack is True
    assert profile.relaxed_security_context is False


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
