"""Pointer service: short-lived payload storage, TTL, size limit, lazy cleanup, CLI purge."""

from __future__ import annotations

import base64
import binascii
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from app.middleware.error_handler import ApiError
from app.models.pointer import MemoryPointer

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

POINTER_PREFIX = "ptr_"


def generate_pointer_id() -> str:
    """Return a 26-char pointer ID (ptr_ + 22 chars from token_urlsafe(16))."""
    return f"{POINTER_PREFIX}{secrets.token_urlsafe(16)}"


def decode_pointer_payload(content: str, *, is_base64: bool) -> bytes:
    if not is_base64:
        return content.encode("utf-8")
    try:
        return base64.b64decode(content.encode("ascii"), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(422, "validation_error", "Invalid base64 payload") from exc


async def create_pointer(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    raw_bytes: bytes,
    content_type: str = "text/plain",
    ttl_seconds: int = 3600,
    max_bytes: int = 524_288,
) -> MemoryPointer:
    content_size = len(raw_bytes)
    if content_size == 0:
        raise ApiError(422, "validation_error", "Pointer content must not be empty")
    if content_size > max_bytes:
        raise ApiError(
            413,
            "payload_too_large",
            f"Pointer size ({content_size} bytes) exceeds maximum ({max_bytes} bytes)",
        )

    now = datetime.now(UTC)
    pointer = MemoryPointer(
        id=generate_pointer_id(),
        namespace_id=namespace_id,
        content=raw_bytes,
        content_type=content_type,
        content_size=content_size,
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    session.add(pointer)
    await session.commit()
    await session.refresh(pointer)
    return pointer


async def get_pointer(
    session: AsyncSession,
    pointer_id: str,
    namespace_id: uuid.UUID,
) -> MemoryPointer:
    stmt = select(MemoryPointer).where(
        MemoryPointer.id == pointer_id,
        MemoryPointer.namespace_id == namespace_id,
    )
    pointer = (await session.execute(stmt)).scalar_one_or_none()
    if pointer is None:
        raise ApiError(404, "not_found", "Pointer not found")

    now = datetime.now(UTC)
    if pointer.expires_at <= now:
        # Lazy cleanup on access
        await session.execute(
            delete(MemoryPointer).where(
                MemoryPointer.id == pointer_id,
                MemoryPointer.namespace_id == namespace_id,
            )
        )
        await session.commit()
        raise ApiError(404, "not_found", "Pointer not found")

    return pointer


async def list_pointers(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[MemoryPointer]:
    now = datetime.now(UTC)
    stmt = (
        select(MemoryPointer)
        .where(
            MemoryPointer.namespace_id == namespace_id,
            MemoryPointer.expires_at > now,
        )
        .order_by(MemoryPointer.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def delete_pointer(
    session: AsyncSession,
    pointer_id: str,
    namespace_id: uuid.UUID,
) -> None:
    # Verify existence (and lazily clean up if expired, returning 404)
    await get_pointer(session, pointer_id, namespace_id)
    await session.execute(
        delete(MemoryPointer).where(
            MemoryPointer.id == pointer_id,
            MemoryPointer.namespace_id == namespace_id,
        )
    )
    await session.commit()


async def purge_expired_pointers(session: AsyncSession) -> int:
    """Hard-delete all expired pointers across all namespaces. Returns deleted row count."""
    now = datetime.now(UTC)
    result = await session.execute(delete(MemoryPointer).where(MemoryPointer.expires_at <= now))
    await session.commit()
    return int(result.rowcount or 0)
