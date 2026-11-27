import base64
import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.error_handler import ApiError
from app.models.api_key import ApiKey

KEY_PREFIX_STRING = "memora_"
SESSION_COOKIE_NAME = "memora_session"
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class AuthContext:
    namespace_id: uuid.UUID
    key_id: uuid.UUID
    auth_type: Literal["bearer", "session"]


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_key, key_hash, key_prefix)."""
    raw_key = f"{KEY_PREFIX_STRING}{secrets.token_urlsafe(32)}"
    key_hash = hash_api_key(raw_key)
    key_prefix = raw_key[:10]
    return raw_key, key_hash, key_prefix


def sign_session_token(
    namespace_id: uuid.UUID,
    key_id: uuid.UUID,
    secret: str,
    expires_at: datetime,
) -> str:
    payload = {
        "ns": str(namespace_id),
        "kid": str(key_id),
        "exp": int(expires_at.timestamp()),
    }
    encoded_payload = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    sig = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{encoded_payload}.{sig}"


def verify_session_token(token: str, secret: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    if "." not in token:
        return None
    encoded_payload, sig = token.split(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        raw_json = base64.urlsafe_b64decode(encoded_payload.encode("ascii")).decode("utf-8")
        data = json.loads(raw_json)
        exp = int(data["exp"])
        if exp <= int(datetime.now(UTC).timestamp()):
            return None
        return uuid.UUID(data["ns"]), uuid.UUID(data["kid"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession]:
    async with request.app.state.database.session_factory() as session:
        yield session


async def validate_api_key(session: AsyncSession, raw_key: str) -> ApiKey:
    if not raw_key or not raw_key.startswith(KEY_PREFIX_STRING):
        raise ApiError(401, "unauthorized", "Invalid, revoked, or expired API key")

    key_hash = hash_api_key(raw_key)
    stmt = select(ApiKey).where(ApiKey.key_hash == key_hash)
    result = await session.execute(stmt)
    api_key = result.scalar_one_or_none()

    now = datetime.now(UTC)
    if api_key is None or api_key.is_revoked:
        raise ApiError(401, "unauthorized", "Invalid, revoked, or expired API key")
    if api_key.expires_at is not None and api_key.expires_at <= now:
        raise ApiError(401, "unauthorized", "Invalid, revoked, or expired API key")

    await session.execute(
        update(ApiKey).where(ApiKey.id == api_key.id).values(last_used_at=now)
    )
    await session.commit()
    return api_key


async def _authenticate_from_request(request: Request, session: AsyncSession) -> AuthContext:
    auth_header = request.headers.get("Authorization")
    if auth_header:
        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise ApiError(401, "unauthorized", "Invalid authorization header")
        api_key = await validate_api_key(session, parts[1].strip())
        return AuthContext(
            namespace_id=api_key.namespace_id,
            key_id=api_key.id,
            auth_type="bearer",
        )

    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if session_cookie:
        if request.method in _MUTATING_METHODS:
            csrf_header = request.headers.get("X-Requested-With")
            if csrf_header != "XMLHttpRequest":
                raise ApiError(403, "forbidden", "Missing required CSRF header")

        settings = request.app.state.settings
        parsed = verify_session_token(session_cookie, settings.session_secret_key)
        if parsed is None:
            raise ApiError(401, "unauthorized", "Invalid or expired session")

        namespace_id, key_id = parsed
        stmt = select(ApiKey).where(
            ApiKey.id == key_id,
            ApiKey.namespace_id == namespace_id,
        )
        result = await session.execute(stmt)
        api_key = result.scalar_one_or_none()
        now = datetime.now(UTC)
        if api_key is None or api_key.is_revoked:
            raise ApiError(401, "unauthorized", "Session key is invalid or revoked")
        if api_key.expires_at is not None and api_key.expires_at <= now:
            raise ApiError(401, "unauthorized", "Session key has expired")

        return AuthContext(
            namespace_id=api_key.namespace_id,
            key_id=api_key.id,
            auth_type="session",
        )

    raise ApiError(401, "unauthorized", "Authentication credentials were not provided")


async def require_auth(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> AuthContext:
    return await _authenticate_from_request(request, session)


def _is_valid_admin_token(request: Request) -> bool:
    provided = request.headers.get("X-Admin-Token")
    expected = request.app.state.settings.admin_token
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


async def require_admin(request: Request) -> None:
    if not _is_valid_admin_token(request):
        raise ApiError(401, "unauthorized", "Invalid or missing admin token")


async def require_admin_or_auth(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> AuthContext | None:
    if request.headers.get("X-Admin-Token") is not None:
        if not _is_valid_admin_token(request):
            raise ApiError(401, "unauthorized", "Invalid admin token")
        return None
    return await _authenticate_from_request(request, session)


def compute_session_expiry(ttl_seconds: int) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=ttl_seconds)
