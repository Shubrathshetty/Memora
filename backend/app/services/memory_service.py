"""Memory CRUD business logic."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, func, select, text, update

from app.middleware.error_handler import ApiError
from app.models.compaction import CompactionRun, CompactionSource
from app.models.memory import Memory
from app.services.embedding import embed_text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

# Validation constants
MAX_TAGS_COUNT = 20
MAX_TAG_LENGTH = 50
MAX_METADATA_SIZE_BYTES = 4096

ALLOWED_SORT_FIELDS = {"created_at", "updated_at", "importance", "title"}
ALLOWED_SORT_ORDERS = {"asc", "desc"}

_UNSET: Any = object()


def _validate_tags(tags: list[str] | None) -> None:
    if tags is None:
        return
    if len(tags) > MAX_TAGS_COUNT:
        raise ApiError(422, "validation_error", f"Maximum {MAX_TAGS_COUNT} tags allowed")
    for tag in tags:
        if len(tag) > MAX_TAG_LENGTH:
            raise ApiError(
                422, "validation_error", f"Tag length must not exceed {MAX_TAG_LENGTH} characters"
            )
        if not tag.strip():
            raise ApiError(422, "validation_error", "Tags must not be empty strings")


def _validate_metadata(metadata: dict | None) -> None:
    if metadata is None:
        return
    serialized = json.dumps(metadata, separators=(",", ":"))
    if len(serialized.encode("utf-8")) > MAX_METADATA_SIZE_BYTES:
        raise ApiError(
            422,
            "validation_error",
            f"Metadata size must not exceed {MAX_METADATA_SIZE_BYTES} bytes",
        )


async def create_memory(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    title: str,
    content: str,
    tags: list[str] | None = None,
    category: str | None = None,
    importance: float = 0.5,
    metadata: dict | None = None,
    source: str | None = None,
    expires_at: datetime | None = None,
) -> Memory:
    _validate_tags(tags)
    _validate_metadata(metadata)

    embedding = embed_text(f"{title} {content}")

    memory = Memory(
        namespace_id=namespace_id,
        title=title,
        content=content,
        tags=tags or [],
        category=category,
        importance=importance,
        metadata_=metadata or {},
        source=source,
        embedding=embedding,
        expires_at=expires_at,
    )

    session.add(memory)
    await session.flush()

    # Set search_vector using parameterized SQL
    await session.execute(
        text(
            "UPDATE memories SET search_vector = "
            "setweight(to_tsvector('english', :title), 'A') || "
            "setweight(to_tsvector('english', :content), 'B') "
            "WHERE id = :id"
        ).bindparams(title=title, content=content, id=memory.id)
    )

    await session.commit()
    await session.refresh(memory)
    return memory


async def get_memory(
    session: AsyncSession,
    memory_id: uuid.UUID,
    namespace_id: uuid.UUID,
) -> Memory:
    stmt = select(Memory).where(
        Memory.id == memory_id,
        Memory.namespace_id == namespace_id,
    )
    result = await session.execute(stmt)
    memory = result.scalar_one_or_none()

    if memory is None:
        raise ApiError(404, "not_found", "Memory not found")

    now = datetime.now(UTC)
    if memory.expires_at is not None and memory.expires_at <= now:
        raise ApiError(404, "not_found", "Memory not found")

    return memory


async def list_memories(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    limit: int = 20,
    offset: int = 0,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    category: str | None = None,
    tags: list[str] | None = None,
) -> tuple[list[Memory], int]:
    if sort_by not in ALLOWED_SORT_FIELDS:
        raise ApiError(
            422,
            "validation_error",
            f"sort_by must be one of: {', '.join(sorted(ALLOWED_SORT_FIELDS))}",
        )
    if sort_order not in ALLOWED_SORT_ORDERS:
        raise ApiError(422, "validation_error", "sort_order must be 'asc' or 'desc'")

    now = datetime.now(UTC)
    base_filter = [
        Memory.namespace_id == namespace_id,
        (Memory.expires_at.is_(None)) | (Memory.expires_at > now),
    ]

    if category is not None:
        base_filter.append(Memory.category == category)
    if tags:
        base_filter.append(Memory.tags.overlap(tags))

    # Count
    count_stmt = select(func.count()).select_from(Memory).where(*base_filter)
    total = (await session.execute(count_stmt)).scalar() or 0

    # Query
    sort_column = getattr(Memory, sort_by)
    order = sort_column.desc() if sort_order == "desc" else sort_column.asc()

    stmt = select(Memory).where(*base_filter).order_by(order).offset(offset).limit(limit)
    result = await session.execute(stmt)
    memories = list(result.scalars().all())

    return memories, total


async def update_memory(
    session: AsyncSession,
    memory_id: uuid.UUID,
    namespace_id: uuid.UUID,
    *,
    title: Any = _UNSET,
    content: Any = _UNSET,
    tags: Any = _UNSET,
    category: Any = _UNSET,
    importance: Any = _UNSET,
    metadata: Any = _UNSET,
    source: Any = _UNSET,
    expires_at: Any = _UNSET,
) -> Memory:
    memory = await get_memory(session, memory_id, namespace_id)

    if tags is not _UNSET:
        _validate_tags(tags)
    if metadata is not _UNSET:
        _validate_metadata(metadata)

    values: dict = {"updated_at": datetime.now(UTC)}
    content_changed = False

    if title is not _UNSET:
        values["title"] = title
        content_changed = True
    if content is not _UNSET:
        values["content"] = content
        content_changed = True
    if tags is not _UNSET:
        values["tags"] = tags
    if category is not _UNSET:
        values["category"] = category
    if importance is not _UNSET:
        values["importance"] = importance
    if metadata is not _UNSET:
        values["metadata_"] = metadata
    if source is not _UNSET:
        values["source"] = source
    if expires_at is not _UNSET:
        values["expires_at"] = expires_at

    if content_changed:
        new_title = values.get("title", memory.title)
        new_content = values.get("content", memory.content)
        values["embedding"] = embed_text(f"{new_title} {new_content}")

    if len(values) > 1:  # more than just updated_at
        stmt = (
            update(Memory)
            .where(Memory.id == memory_id, Memory.namespace_id == namespace_id)
            .values(**values)
        )
        await session.execute(stmt)

        if content_changed:
            new_title = values.get("title", memory.title)
            new_content = values.get("content", memory.content)
            await session.execute(
                text(
                    "UPDATE memories SET search_vector = "
                    "setweight(to_tsvector('english', :title), 'A') || "
                    "setweight(to_tsvector('english', :content), 'B') "
                    "WHERE id = :id"
                ).bindparams(title=new_title, content=new_content, id=memory_id)
            )

        await session.commit()
        await session.refresh(memory)

    return memory


async def delete_memory(
    session: AsyncSession,
    memory_id: uuid.UUID,
    namespace_id: uuid.UUID,
) -> None:
    # Verify it exists and is not expired
    await get_memory(session, memory_id, namespace_id)

    # 1. Find all compaction_sources where source_memory_id = memory_id
    source_refs_stmt = select(CompactionSource.summary_memory_id).where(
        CompactionSource.source_memory_id == memory_id
    )
    summary_ids = set((await session.execute(source_refs_stmt)).scalars().all())

    if summary_ids:
        # 2. Mark compaction_runs as invalidated before deleting summaries
        #    (FK summary_memory_id is ON DELETE SET NULL)
        await session.execute(
            update(CompactionRun)
            .where(
                CompactionRun.namespace_id == namespace_id,
                CompactionRun.summary_memory_id.in_(summary_ids),
            )
            .values(status="invalidated")
        )

        # 3. Delete all compaction_sources for those summaries
        await session.execute(
            delete(CompactionSource).where(CompactionSource.summary_memory_id.in_(summary_ids))
        )

        # 4. Hard-delete all summary memories
        await session.execute(
            delete(Memory).where(
                Memory.id.in_(summary_ids),
                Memory.namespace_id == namespace_id,
            )
        )

    # 5. Delete the original memory
    stmt = delete(Memory).where(
        Memory.id == memory_id,
        Memory.namespace_id == namespace_id,
    )
    await session.execute(stmt)
    await session.commit()
