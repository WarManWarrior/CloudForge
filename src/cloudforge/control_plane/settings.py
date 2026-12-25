"""Strict control-plane settings loaded from the environment."""

from __future__ import annotations

import logging
import os
import re
import secrets
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

logger = logging.getLogger(__name__)

_WEAK_SECRETS = {
    "secret",
    "changeme",
    "change-me",
    "password",
    "test",
    "test-secret",
    "development",
    "production",
}
_WEAK_PREFIXES = ("replace", "change", "example", "placeholder", "your-")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


def _env_secret(name: str) -> SecretStr | None:
    raw = os.getenv(name)
    return SecretStr(raw) if raw else None


_S3_REGION_HOST_RE = re.compile(r"^s3\.[a-z0-9-]+\.amazonaws\.com$")
_S3_GLOBAL_HOST_RE = re.compile(r"^s3\.amazonaws\.com$")
_S3_VIRTUAL_HOST_RE = re.compile(
    r"^(?P<bucket>.+)\.s3(?:\.(?P<region>[a-z0-9-]+))?\.amazonaws\.com$"
)
_S3_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")


def _is_valid_bucket_name(value: str) -> bool:
    return bool(_S3_BUCKET_RE.match(value)) and not any(
        token in value for token in ("..", ".-", "-.")
    )


def is_s3_cfn_template_url(value: str) -> bool:
    """Return True only for HTTPS S3 object URLs CloudFormation can fetch.

    CloudFormation QuickCreate rejects non-S3 template locations, so accepting
    an arbitrary HTTPS URL would produce a link that fails at stack creation (or
    embeds an attacker-chosen endpoint in the console URL). Both virtual-hosted
    and path-style S3 URLs are accepted; anything with credentials, a port, a
    query, or a fragment is rejected.
    """

    raw = (value or "").strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() for ch in raw):
        return False
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or parts.query or parts.fragment:
        return False
    if parts.username or parts.password or port is not None:
        return False
    host = (parts.hostname or "").lower()
    path = parts.path
    if not path or path == "/" or ".." in path.split("/"):
        return False
    segments = [segment for segment in path.split("/") if segment]
    if not segments:
        return False
    if _S3_GLOBAL_HOST_RE.match(host) or _S3_REGION_HOST_RE.match(host):
        # Path style: /<bucket>/<key>
        return len(segments) >= 2 and _is_valid_bucket_name(segments[0])
    match = _S3_VIRTUAL_HOST_RE.match(host)
    if match:
        # Virtual-hosted style: <bucket>.s3[.<region>].amazonaws.com/<key>
        return _is_valid_bucket_name(match.group("bucket"))
    return False


class Settings(BaseModel):
    """Runtime configuration for the API and runner services."""

    model_config = ConfigDict(extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    service_role: Literal["api", "runner"] = "api"
    debug: bool = False
    jwt_secret: SecretStr | None = None
    jwt_issuer: str = "cloudforge"
    jwt_audience: str = "cloudforge-api"
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=7, ge=1, le=30)
    cookie_secure: bool = False
    cors_origins: list[str] = Field(default_factory=list)
    db_path: Path = Path("var/cloudforge.db")
    artifact_root: Path = Path("var/artifacts")
    workspace_root: Path = Path("var/workspace")
    evidence_root: Path = Path("artifacts")
    benchmark_root: Path = Path("benchmarks")
    runner_url: str = "http://runner:8001"
    api_internal_url: str = "http://api:8000"
    runner_token: SecretStr | None = None
    runner_mode: Literal["simulation", "real"] = "simulation"
    research_ui: bool = True
    sandbox_builder: Literal["rootless_buildkit", "legacy_docker"] = "rootless_buildkit"
    buildkit_image: str = "moby/buildkit:v0.24.0-rootless"
    build_network: str = "cloudforge-build"
    build_mode: Literal["host", "compose"] = "host"
    sandbox_in_network: bool = False
    sandbox_network: str = "cloudforge-sandbox-isolated"
    build_cpu: float = 2.0
    build_memory: str = "2g"
    build_pids: int = 512
    build_state_size: str = "1536m"
    build_tmp_size: str = "256m"
    build_timeout_seconds: int = 900
    build_max_image_bytes: int = 2_000_000_000
    k6_volume: str | None = None
    k6_root: Path = Path("/var/lib/cloudforge/k6")
    paketo_enabled: bool = True
    paketo_builder: str = (
        "paketobuildpacks/builder-jammy-base:latest"
        "@sha256:7c071a4c9acea364c3f2867e2c7c5941a90f21242a96b63a786ebb3bb1e43eea"
    )
    paketo_pack_version: str = "v0.40.11"
    paketo_image: str = "cloudforge-paketo:local"
    paketo_cpu: float = 2.0
    paketo_memory: str = "4g"
    paketo_pids: int = 1024
    paketo_timeout_seconds: int = 1800
    paketo_max_image_bytes: int = 2_000_000_000
    chat_provider: Literal["fallback", "gemini", "bedrock"] = "fallback"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.0-flash"
    bedrock_region: str | None = None
    bedrock_model_id: str = "anthropic.claude-3-5-sonnet-20240620-v1:0"
    admission_token: SecretStr | None = None
    # Deprecated: the onboarding studio takes the account ID from the user.
    aws_account_id: str = Field(default="", pattern=r"^(?:\d{12})?$")
    cfn_template_url: str = ""
    aws_verify_mode: Literal["live", "mock"] = "live"
    deploy_mode: Literal["dry_run", "live"] = "dry_run"
    deploy_workspace_root: Path = Path("var/deployments")
    deploy_terraform_bin: str | None = None
    deploy_timeout_seconds: int = Field(default=1800, ge=60, le=7200)
    deploy_external_validation: bool = False
    deploy_starter_credits_usd: float = Field(default=100.0, ge=0.0)
    ecs_autoscaler_enabled: bool = False
    ecs_autoscaler_interval_sec: int = Field(default=60, ge=10, le=3600)
    deploy_default_cpu: int = Field(default=256, ge=256, le=16384)
    deploy_default_memory: int = Field(default=512, ge=512, le=122880)
    deploy_default_desired_count: int = Field(default=1, ge=1, le=10)
    auth_rate_limit: int = Field(default=20, ge=1)
    chat_rate_limit: int = Field(default=30, ge=1)
    project_rate_limit: int = Field(default=10, ge=1)
    pr_rate_limit: int = Field(default=6, ge=1)
    pr_rate_burst: int = Field(default=3, ge=0)
    simulation_rate_limit: int = Field(default=10, ge=1)
    simulation_rate_burst: int = Field(default=3, ge=0)
    run_poll_rate_limit: int = Field(default=120, ge=1)
    run_poll_rate_burst: int = Field(default=30, ge=0)
    admin_rate_limit: int = Field(default=60, ge=1)
    admin_rate_burst: int = Field(default=20, ge=0)
    rate_window_seconds: int = Field(default=60, ge=1)
    max_message_length: int = Field(default=4000, ge=1, le=20000)
    max_request_bytes: int = Field(default=2_000_000, ge=1024)
    access_token_cookie: str = "cf_access"
    refresh_token_cookie: str = "cf_refresh"
    csrf_cookie: str = "cf_csrf"
    csrf_header: str = "X-CSRF-Token"
    runner_token_header: str = "X-CloudForge-Runner-Token"

    @field_validator("runner_url")
    @classmethod
    def _validate_runner_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("runner_url must be an http(s) URL")
        return value.rstrip("/")

    @field_validator("cors_origins")
    @classmethod
    def _validate_origins(cls, value: list[str]) -> list[str]:
        cleaned = [origin.strip().rstrip("/") for origin in value if origin.strip()]
        if "*" in cleaned:
            raise ValueError("wildcard CORS origins are not allowed with credentials")
        return cleaned

    @classmethod
    def from_env(cls) -> Settings:
        env = os.getenv("CLOUDFORGE_ENV", "development").strip().lower()
        if env not in {"development", "test", "production"}:
            env = "development"
        origins = [
            item.strip()
            for item in os.getenv("CLOUDFORGE_CORS_ORIGINS", "").split(",")
            if item.strip()
        ]
        provider = os.getenv("CLOUDFORGE_CHAT_PROVIDER", "fallback").strip().lower()
        if provider not in {"fallback", "gemini", "bedrock"}:
            provider = "fallback"
        deploy_mode = (
            os.getenv("CLOUDFORGE_DEPLOY_MODE", "dry_run").strip().lower()
        )
        if deploy_mode not in {"dry_run", "live"}:
            deploy_mode = "dry_run"
        settings = cls(
            env=env,
            service_role=os.getenv("CLOUDFORGE_SERVICE_ROLE", "api").strip().lower(),
            debug=_env_bool("CLOUDFORGE_DEBUG", False),
            jwt_secret=_env_secret("CLOUDFORGE_JWT_SECRET"),
            jwt_issuer=os.getenv("CLOUDFORGE_JWT_ISSUER", "cloudforge"),
            jwt_audience=os.getenv("CLOUDFORGE_JWT_AUDIENCE", "cloudforge-api"),
            access_token_minutes=_env_int("CLOUDFORGE_ACCESS_TOKEN_MINUTES", 15),
            refresh_token_days=_env_int("CLOUDFORGE_REFRESH_TOKEN_DAYS", 7),
            cookie_secure=_env_bool("CLOUDFORGE_COOKIE_SECURE", env == "production"),
            cors_origins=origins,
            db_path=Path(os.getenv("CLOUDFORGE_DB_PATH", "var/cloudforge.db")),
            artifact_root=Path(os.getenv("CLOUDFORGE_ARTIFACT_ROOT", "var/artifacts")),
            workspace_root=Path(os.getenv("CLOUDFORGE_WORKSPACE_ROOT", "var/workspace")),
            evidence_root=Path(os.getenv("CLOUDFORGE_EVIDENCE_ROOT", "artifacts")),
            benchmark_root=Path(
                os.getenv("CLOUDFORGE_BENCHMARK_ROOT", "benchmarks")
            ),
            runner_url=os.getenv("CLOUDFORGE_RUNNER_URL", "http://runner:8001"),
            api_internal_url=os.getenv(
                "CLOUDFORGE_API_INTERNAL_URL", "http://api:8000"
            ).rstrip("/"),
            runner_token=_env_secret("CLOUDFORGE_RUNNER_TOKEN"),
            runner_mode=os.getenv("CLOUDFORGE_RUNNER_MODE", "simulation").strip().lower(),
            research_ui=_env_bool("CLOUDFORGE_ENABLE_RESEARCH_UI", True),
            sandbox_builder=os.getenv(
                "CLOUDFORGE_SANDBOX_BUILDER", "rootless_buildkit"
            ).strip().lower(),
            buildkit_image=os.getenv(
                "CLOUDFORGE_BUILDKIT_IMAGE", "moby/buildkit:v0.24.0-rootless"
            ).strip(),
            build_network=os.getenv(
                "CLOUDFORGE_BUILD_NETWORK", "cloudforge-build"
            ).strip(),
            build_mode=os.getenv("CLOUDFORGE_BUILD_MODE", "host").strip().lower(),
            sandbox_in_network=_env_bool("CLOUDFORGE_SANDBOX_IN_NETWORK", False),
            sandbox_network=os.getenv(
                "CLOUDFORGE_SANDBOX_NETWORK", "cloudforge-sandbox-isolated"
            ).strip() or "cloudforge-sandbox-isolated",
            build_cpu=float(os.getenv("CLOUDFORGE_BUILD_CPU", "2")),
            build_memory=os.getenv("CLOUDFORGE_BUILD_MEMORY", "2g").strip(),
            build_pids=_env_int("CLOUDFORGE_BUILD_PIDS", 512),
            build_state_size=os.getenv(
                "CLOUDFORGE_BUILD_STATE_SIZE", "1536m"
            ).strip(),
            build_tmp_size=os.getenv("CLOUDFORGE_BUILD_TMP_SIZE", "256m").strip(),
            build_timeout_seconds=_env_int("CLOUDFORGE_BUILD_TIMEOUT_SECONDS", 900),
            build_max_image_bytes=_env_int(
                "CLOUDFORGE_BUILD_MAX_IMAGE_BYTES", 2_000_000_000
            ),
            k6_volume=(os.getenv("CLOUDFORGE_K6_VOLUME") or "").strip() or None,
            k6_root=Path(os.getenv("CLOUDFORGE_K6_ROOT", "/var/lib/cloudforge/k6")),
            paketo_enabled=_env_bool("CLOUDFORGE_PAKETO_ENABLED", True),
            paketo_builder=os.getenv(
                "CLOUDFORGE_PAKETO_BUILDER",
                "paketobuildpacks/builder-jammy-base:latest"
                "@sha256:7c071a4c9acea364c3f2867e2c7c5941a90f21242a96b63a786ebb3bb1e43eea",
            ).strip(),
            paketo_pack_version=os.getenv(
                "CLOUDFORGE_PAKETO_PACK_VERSION", "v0.40.11"
            ).strip(),
            paketo_image=os.getenv(
                "CLOUDFORGE_PAKETO_IMAGE", "cloudforge-paketo:local"
            ).strip(),
            paketo_cpu=float(os.getenv("CLOUDFORGE_PAKETO_CPU", "2")),
            paketo_memory=os.getenv("CLOUDFORGE_PAKETO_MEMORY", "4g").strip(),
            paketo_pids=_env_int("CLOUDFORGE_PAKETO_PIDS", 1024),
            paketo_timeout_seconds=_env_int(
                "CLOUDFORGE_PAKETO_TIMEOUT_SECONDS", 1800
            ),
            paketo_max_image_bytes=_env_int(
                "CLOUDFORGE_PAKETO_MAX_IMAGE_BYTES", 2_000_000_000
            ),
            chat_provider=provider,
            gemini_api_key=_env_secret("GEMINI_API_KEY"),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
            bedrock_region=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"),
            bedrock_model_id=os.getenv(
                "BEDROCK_MODEL_ID", "anthropic.claude-3-5-sonnet-20240620-v1:0"
            ),
            admission_token=_env_secret("CF_ADMISSION_TOKEN"),
            aws_account_id=os.getenv("CLOUDFORGE_AWS_ACCOUNT_ID", "").strip(),
            cfn_template_url=os.getenv(
                "CLOUDFORGE_CFN_TEMPLATE_URL",
                "https://raw.githubusercontent.com/WarManWarrior/CloudForge/main/"
                "deploy/aws/cloudforge-byo-aws-role.yaml",
            ).strip(),
            aws_verify_mode=os.getenv(
                "CLOUDFORGE_AWS_VERIFY_MODE", "live"
            ).strip().lower(),
            deploy_mode=deploy_mode,
            deploy_workspace_root=Path(
                os.getenv("CLOUDFORGE_DEPLOY_WORKSPACE_ROOT", "var/deployments")
            ),
            deploy_terraform_bin=(
                os.getenv("CLOUDFORGE_TERRAFORM_BIN") or ""
            ).strip()
            or None,
            deploy_timeout_seconds=_env_int(
                "CLOUDFORGE_DEPLOY_TIMEOUT_SECONDS", 1800
            ),
            ecs_autoscaler_enabled=_env_bool(
                "CLOUDFORGE_ECS_AUTOSCALER_ENABLED",
                deploy_mode == "live" and env != "test",
            ),
            ecs_autoscaler_interval_sec=_env_int(
                "CLOUDFORGE_ECS_AUTOSCALER_INTERVAL_SEC", 60
            ),
            deploy_external_validation=_env_bool(
                "CLOUDFORGE_DEPLOY_EXTERNAL_VALIDATION", False
            ),
            deploy_starter_credits_usd=_env_float(
                "CLOUDFORGE_DEPLOY_STARTER_CREDITS_USD", 100.0
            ),
            deploy_default_cpu=_env_int("CLOUDFORGE_DEPLOY_DEFAULT_CPU", 256),
            deploy_default_memory=_env_int(
                "CLOUDFORGE_DEPLOY_DEFAULT_MEMORY", 512
            ),
            deploy_default_desired_count=_env_int(
                "CLOUDFORGE_DEPLOY_DEFAULT_DESIRED_COUNT", 1
            ),
            auth_rate_limit=_env_int("CLOUDFORGE_AUTH_RATE_LIMIT", 20),
            chat_rate_limit=_env_int("CLOUDFORGE_CHAT_RATE_LIMIT", 30),
            project_rate_limit=_env_int("CLOUDFORGE_PROJECT_RATE_LIMIT", 10),
            pr_rate_limit=_env_int("CLOUDFORGE_PR_RATE_LIMIT", 6),
            pr_rate_burst=_env_int("CLOUDFORGE_PR_RATE_BURST", 3),
            simulation_rate_limit=_env_int("CLOUDFORGE_SIMULATION_RATE_LIMIT", 10),
            simulation_rate_burst=_env_int("CLOUDFORGE_SIMULATION_RATE_BURST", 3),
            run_poll_rate_limit=_env_int("CLOUDFORGE_RUN_POLL_RATE_LIMIT", 120),
            run_poll_rate_burst=_env_int("CLOUDFORGE_RUN_POLL_RATE_BURST", 30),
            admin_rate_limit=_env_int("CLOUDFORGE_ADMIN_RATE_LIMIT", 60),
            admin_rate_burst=_env_int("CLOUDFORGE_ADMIN_RATE_BURST", 20),
            rate_window_seconds=_env_int("CLOUDFORGE_RATE_WINDOW_SECONDS", 60),
            max_message_length=_env_int("CLOUDFORGE_MAX_MESSAGE_LENGTH", 4000),
            max_request_bytes=_env_int("CLOUDFORGE_MAX_REQUEST_BYTES", 2_000_000),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.cfn_template_url and not is_s3_cfn_template_url(self.cfn_template_url):
            message = (
                "CLOUDFORGE_CFN_TEMPLATE_URL must be an https Amazon S3 object URL "
                "(for example https://<bucket>.s3.<region>.amazonaws.com/"
                "cloudforge-byo-aws-role.yaml); other URLs cannot be used by "
                "CloudFormation QuickCreate."
            )
            if self.env == "production":
                raise ValueError(message)
            logger.warning("%s Quick-create links are disabled.", message)
        if self.env == "production":
            if self.sandbox_builder == "legacy_docker":
                raise ValueError(
                    "CLOUDFORGE_SANDBOX_BUILDER=legacy_docker is not allowed in production"
                )
            if self.paketo_enabled and not self.paketo_builder:
                raise ValueError(
                    "CLOUDFORGE_PAKETO_BUILDER is required when Paketo is enabled"
                )
            if self.service_role == "runner":
                if self.runner_token is None:
                    raise ValueError("CLOUDFORGE_RUNNER_TOKEN is required by the runner")
                runner_token = self.runner_token.get_secret_value()
                if (
                    len(runner_token) < 32
                    or runner_token.lower() in _WEAK_SECRETS
                    or runner_token.lower().startswith(_WEAK_PREFIXES)
                ):
                    raise ValueError("CLOUDFORGE_RUNNER_TOKEN must be a strong 32+ byte secret")
                if not self.workspace_root.is_absolute():
                    raise ValueError("CLOUDFORGE_WORKSPACE_ROOT must be absolute in production")
                if not self.evidence_root.is_absolute():
                    raise ValueError("CLOUDFORGE_EVIDENCE_ROOT must be absolute in production")
                if not self.api_internal_url.startswith("http://api:"):
                    raise ValueError("runner API callback must use the internal api service")
                return
            if self.jwt_secret is None:
                raise ValueError("CLOUDFORGE_JWT_SECRET is required in production")
            secret = self.jwt_secret.get_secret_value()
            if len(secret) < 32 or secret.lower() in _WEAK_SECRETS or secret.lower().startswith(
                _WEAK_PREFIXES
            ):
                raise ValueError("CLOUDFORGE_JWT_SECRET must be a strong 32+ byte secret")
            if not self.cookie_secure:
                raise ValueError("CLOUDFORGE_COOKIE_SECURE must be true in production")
            if self.debug:
                raise ValueError("CLOUDFORGE_DEBUG must be false in production")
            if not self.cors_origins:
                raise ValueError("CLOUDFORGE_CORS_ORIGINS must be configured in production")
            if self.runner_token is None:
                raise ValueError("CLOUDFORGE_RUNNER_TOKEN is required in production")
            runner_token = self.runner_token.get_secret_value()
            if (
                len(runner_token) < 32
                or runner_token.lower() in _WEAK_SECRETS
                or runner_token.lower().startswith(_WEAK_PREFIXES)
            ):
                raise ValueError("CLOUDFORGE_RUNNER_TOKEN must be a strong 32+ byte secret")
            if self.deploy_mode == "live" and not self.deploy_workspace_root.is_absolute():
                raise ValueError(
                    "CLOUDFORGE_DEPLOY_WORKSPACE_ROOT must be absolute in production"
                )
            if not self.db_path.is_absolute():
                raise ValueError("CLOUDFORGE_DB_PATH must be absolute in production")
            if self.chat_provider == "gemini":
                if self.gemini_api_key is None:
                    raise ValueError(
                        "GEMINI_API_KEY is required when CLOUDFORGE_CHAT_PROVIDER=gemini"
                    )
                if self.gemini_api_key.get_secret_value().lower().startswith(
                    _WEAK_PREFIXES
                ):
                    raise ValueError("GEMINI_API_KEY must not be a placeholder")
            if self.chat_provider == "bedrock" and not self.bedrock_region:
                raise ValueError("AWS_REGION is required when CLOUDFORGE_CHAT_PROVIDER=bedrock")
        else:
            if self.jwt_secret is None:
                self.jwt_secret = SecretStr(secrets.token_urlsafe(48))
            if self.runner_token is None:
                self.runner_token = SecretStr(secrets.token_urlsafe(32))

    def jwt_secret_value(self) -> str:
        assert self.jwt_secret is not None
        return self.jwt_secret.get_secret_value()

    def runner_token_value(self) -> str:
        assert self.runner_token is not None
        return self.runner_token.get_secret_value()


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]
