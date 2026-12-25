"""Authentication, authorization, request hardening, and input validation."""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from cloudforge.control_plane.db import Database
from cloudforge.control_plane.settings import Settings

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,98}[A-Za-z0-9])?$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
_UI_PATH_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*$")
_GATE_RE = re.compile(r"^[ABCD]$")
_WEAK_PASSWORDS = {
    "password",
    "password123",
    "123456789012",
    "qwertyuiop12",
    "letmein12345",
    "adminadmin12",
}

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)
_DUMMY_HASH = _hasher.hash("cloudforge-dummy-password")


class AuthError(HTTPException):
    def __init__(self, detail: str = "Unauthorized", status_code: int = 401) -> None:
        super().__init__(status_code=status_code, detail=detail)


def hash_password(password: str) -> str:
    validate_password(password)
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def dummy_verify(password: str) -> None:
    try:
        _hasher.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, InvalidHashError):
        pass


def validate_username(username: str) -> str:
    cleaned = username.strip().lower()
    if not _USERNAME_RE.match(cleaned):
        raise ValueError("username must be 3-64 characters using letters, numbers, '.', '_' or '-'")
    return cleaned


def validate_email(email: str) -> str:
    if not isinstance(email, str):
        raise ValueError("email must be a string")
    cleaned = email.strip().lower()
    if len(cleaned) < 5 or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise ValueError("invalid email address")
    return cleaned


def user_is_active(user: dict[str, Any]) -> bool:
    value = user.get("is_active")
    if value is None:
        return not bool(user.get("disabled"))
    return bool(int(value))


def validate_password(password: str) -> str:
    if not isinstance(password, str):
        raise ValueError("password must be a string")
    if len(password) < 12 or len(password) > 128:
        raise ValueError("password must be between 12 and 128 characters")
    if "\x00" in password or not password.strip():
        raise ValueError("password contains invalid characters")
    if password.lower() in _WEAK_PASSWORDS:
        raise ValueError("password is too common")
    return password


def validate_github_url(repo_url: str) -> tuple[str, str, str]:
    if not isinstance(repo_url, str) or len(repo_url) > 300:
        raise ValueError("invalid GitHub repository URL")
    split = urlsplit(repo_url.strip())
    if split.scheme != "https" or split.hostname != "github.com":
        raise ValueError("only https://github.com/<owner>/<repo> URLs are supported")
    if split.username or split.password or split.port or split.query or split.fragment:
        raise ValueError("GitHub URL must not contain credentials, ports, query, or fragment")
    parts = [part for part in split.path.split("/") if part]
    if len(parts) != 2:
        raise ValueError("GitHub URL must contain exactly an owner and repository")
    owner, repo = parts
    if repo.endswith(".git"):
        repo = repo[:-4]
    if owner in {".", ".."} or repo in {".", ".."}:
        raise ValueError("invalid GitHub owner or repository name")
    if not _GITHUB_OWNER_RE.match(owner) or not _GITHUB_REPO_RE.match(repo):
        raise ValueError("invalid GitHub owner or repository name")
    return owner, repo, f"https://github.com/{owner}/{repo}"


def validate_git_ref(ref: str) -> str:
    cleaned = ref.strip()
    if not _GIT_REF_RE.match(cleaned) or ".." in cleaned or cleaned.startswith("-"):
        raise ValueError("invalid Git ref")
    return cleaned


def validate_message(message: str, max_length: int = 4000) -> str:
    if not isinstance(message, str):
        raise ValueError("message must be a string")
    cleaned = "".join(ch for ch in message if ch in "\n\t" or ord(ch) >= 0x20)
    cleaned = cleaned.strip()
    if not cleaned or len(cleaned) > max_length:
        raise ValueError(f"message must be 1-{max_length} characters")
    return cleaned


def validate_gate(gate: str) -> str:
    upper = gate.strip().upper()
    if not _GATE_RE.match(upper):
        raise ValueError("gate must be A, B, C, or D")
    return upper


def validate_ui_page(page: str) -> str:
    """Accept an in-app path only; reject host/scheme and traversal tricks."""
    if (
        not isinstance(page, str)
        or len(page) > 300
        or not page.startswith("/")
        or page.startswith("//")
        or "\\" in page
        or "://" in page
        or ".." in page.split("/")
        or not _UI_PATH_RE.fullmatch(page)
    ):
        raise ValueError("ui_context.page must be a same-origin application path")
    return page


def is_safe_deep_link(value: str) -> bool:
    """Only allow relative same-origin app links in chatbot responses."""
    try:
        parts = urlsplit(value)
        validate_ui_page(parts.path)
        if parts.scheme or parts.netloc or parts.fragment:
            return False
        query = parse_qs(parts.query, strict_parsing=True)
        if set(query) - {"run"}:
            return False
        return all(
            re.fullmatch(r"[A-Za-z0-9-]{1,64}", item)
            for values in query.values()
            for item in values
        )
    except ValueError:
        return False


def ensure_under(base: Path, candidate: Path) -> Path:
    base_resolved = base.resolve()
    candidate_resolved = candidate.resolve()
    if base_resolved not in candidate_resolved.parents and candidate_resolved != base_resolved:
        raise ValueError("path escapes the permitted root")
    return candidate_resolved


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def encode_access_token(user: dict[str, Any], settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user["id"],
        "role": user["role"],
        "ver": int(user["token_version"]),
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    return jwt.encode(payload, settings.jwt_secret_value(), algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.jwt_secret_value(),
            algorithms=["HS256"],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "role", "ver", "exp", "iat", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid or expired session") from exc


def create_session_tokens(
    db: Database, user: dict[str, Any], settings: Settings
) -> tuple[str, str, str]:
    access = encode_access_token(user, settings)
    refresh = secrets.token_urlsafe(48)
    expires_at = (datetime.now(UTC) + timedelta(days=settings.refresh_token_days)).isoformat()
    db.create_refresh_token(user["id"], hash_token(refresh), expires_at)
    csrf = secrets.token_urlsafe(32)
    return access, refresh, csrf


def set_auth_cookies(
    response: Response, access: str, refresh: str, csrf: str, settings: Settings
) -> None:
    common = {
        "httponly": True,
        "samesite": "lax",
        "secure": settings.cookie_secure,
        "path": "/",
    }
    response.set_cookie(
        settings.access_token_cookie,
        access,
        max_age=settings.access_token_minutes * 60,
        **common,
    )
    response.set_cookie(
        settings.refresh_token_cookie,
        refresh,
        max_age=settings.refresh_token_days * 86400,
        **common,
    )
    response.set_cookie(
        settings.csrf_cookie,
        csrf,
        max_age=settings.refresh_token_days * 86400,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name in (
        settings.access_token_cookie,
        settings.refresh_token_cookie,
        settings.csrf_cookie,
    ):
        response.delete_cookie(name, path="/")


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _db(request: Request) -> Database:
    return request.app.state.db


def get_current_user(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    token = request.cookies.get(settings.access_token_cookie)
    if not token:
        raise AuthError("Authentication required")
    payload = decode_access_token(token, settings)
    user = _db(request).get_user_by_id(payload["sub"])
    if (
        user is None
        or not user_is_active(user)
        or user["role"] != payload["role"]
        or int(user["token_version"]) != int(payload["ver"])
    ):
        raise AuthError("Session is no longer valid")
    return user


def require_user(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    return user


def require_admin(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    if user["role"] != "admin":
        raise AuthError("Administrator access required", status_code=403)
    return user


def require_csrf(request: Request) -> None:
    settings = _settings(request)
    cookie = request.cookies.get(settings.csrf_cookie)
    header = request.headers.get(settings.csrf_header)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


class RateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(
        self, key: str, limit: int, window_seconds: int, burst: int = 0
    ) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        effective_limit = max(1, limit + max(0, burst))
        with self._lock:
            events = self._events.setdefault(key, deque())
            while events and events[0] < cutoff:
                events.popleft()
            if len(events) >= effective_limit:
                retry = max(1, int(window_seconds - (now - events[0])) + 1)
                return False, retry
            events.append(now)
            return True, 0


def rate_limited_response(retry: int) -> JSONResponse:
    return JSONResponse(
        {"detail": "Too Many Requests", "code": "rate_limited"},
        status_code=429,
        headers={"Retry-After": str(retry)},
    )


class RateLimitError(Exception):
    def __init__(self, retry: int) -> None:
        self.retry = retry


def rate_limit(
    bucket: str,
    limit_attr: str,
    burst_attr: str,
    *,
    user_dependency: Any = None,
):
    """Create a per-user rate-limit dependency for a route."""

    dependency = user_dependency or require_user

    def _dependency(
        request: Request,
        user: dict[str, Any] = Depends(dependency),  # noqa: B008
    ) -> None:
        settings: Settings = request.app.state.settings
        allowed, retry = request.app.state.rate_limiter.check(
            f"{bucket}:{user['id']}",
            getattr(settings, limit_attr),
            settings.rate_window_seconds,
            burst=getattr(settings, burst_attr),
        )
        if not allowed:
            raise RateLimitError(retry)

    return _dependency


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        settings: Settings = request.app.state.settings
        path = request.url.path
        limit: int | None = None
        name = ""
        read = request.method in {"GET", "HEAD"}
        if read and path == "/api/auth/me":
            # Every page load reads the session; keep it out of the login bucket.
            limit, name = settings.run_poll_rate_limit, "session-read"
        elif path.startswith("/api/auth/") or path == "/api/admin/login":
            limit, name = settings.auth_rate_limit, "auth"
        elif path.startswith("/api/chat/"):
            limit, name = settings.chat_rate_limit, "chat"
        elif read and (path == "/api/projects" or path.endswith("/runs")):
            # Listing is cheap; cloning and starting runs keep the strict bucket.
            limit, name = settings.run_poll_rate_limit, "projects-read"
        elif path == "/api/projects" or path.endswith("/runs"):
            limit, name = settings.project_rate_limit, "projects"
        if limit is not None:
            client = request.client.host if request.client else "unknown"
            allowed, retry = request.app.state.rate_limiter.check(
                f"{name}:{client}", limit, settings.rate_window_seconds
            )
            if not allowed:
                return rate_limited_response(retry)
        return await call_next(request)


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        settings: Settings = request.app.state.settings
        length = request.headers.get("content-length")
        if length is not None and length.isdigit() and int(length) > settings.max_request_bytes:
            return JSONResponse({"detail": "Request body too large"}, status_code=413)
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        settings: Settings = request.app.state.settings
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), camera=(), microphone=()"
        )
        if settings.cookie_secure:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response
