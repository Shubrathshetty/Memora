"""Compaction service: dry-run, idempotent run, advisory lock concurrency, failure rollback."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.middleware.error_handler import ApiError
from app.models.compaction import CompactionRun, CompactionSource
from app.models.memory import Memory
from app.services.embedding import embed_text
from app.services.summarizer import DeterministicSummarizer, Summarizer

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession


def compute_group_hash(memories: Sequence[Memory]) -> str:
    """Compute deterministic SHA-256 hash of sorted source memory IDs."""
    sorted_ids = ",".join(sorted(str(m.id) for m in memories))
    return hashlib.sha256(sorted_ids.encode("utf-8")).hexdigest()


async def find_eligible_memories(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    category: str | None = None,
    tags: list[str] | None = None,
    min_age_days: int = 0,
    max_memories: int = 50,
) -> list[Memory]:
    """Select non-summary, non-expired memories eligible for compaction."""
    now = datetime.now(UTC)
    filters = [
        Memory.namespace_id == namespace_id,
        Memory.is_summary.is_(False),
        (Memory.expires_at.is_(None)) | (Memory.expires_at > now),
    ]
    if category is not None:
        filters.append(Memory.category == category)
    if tags:
        filters.append(Memory.tags.overlap(tags))
    if min_age_days > 0:
        cutoff = now - timedelta(days=min_age_days)
        filters.append(Memory.created_at <= cutoff)

    stmt = (
        select(Memory)
        .where(*filters)
        .order_by(Memory.created_at.asc(), Memory.id.asc())
        .limit(max_memories)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def dry_run_compaction(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    category: str | None = None,
    tags: list[str] | None = None,
    min_age_days: int = 0,
    min_memories: int = 2,
    max_memories: int = 50,
) -> tuple[list[Memory], str | None, bool]:
    """Return eligible memories without writing anything to the database."""
    eligible = await find_eligible_memories(
        session,
        namespace_id,
        category=category,
        tags=tags,
        min_age_days=min_age_days,
        max_memories=max_memories,
    )
    if len(eligible) < min_memories:
        return eligible, None, False

    group_hash = compute_group_hash(eligible)
    existing_stmt = select(CompactionRun).where(
        CompactionRun.namespace_id == namespace_id,
        CompactionRun.group_hash == group_hash,
        CompactionRun.status == "completed",
    )
    existing = (await session.execute(existing_stmt)).scalar_one_or_none()
    return eligible, group_hash, existing is not None


async def list_compaction_runs(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    limit: int = 20,
    offset: int = 0,
) -> list[CompactionRun]:
    stmt = (
        select(CompactionRun)
        .where(CompactionRun.namespace_id == namespace_id)
        .order_by(CompactionRun.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def run_compaction(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    *,
    category: str | None = None,
    tags: list[str] | None = None,
    min_age_days: int = 0,
    min_memories: int = 2,
    max_memories: int = 50,
    summarizer: Summarizer | None = None,
) -> tuple[CompactionRun, Memory, bool]:
    """Execute compaction in one transaction with advisory lock, idempotency, and rollback."""
    active_summarizer: Summarizer = summarizer or DeterministicSummarizer()

    # Serialize concurrent compaction runs for the same namespace
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:ns))").bindparams(ns=str(namespace_id))
    )

    eligible = await find_eligible_memories(
        session,
        namespace_id,
        category=category,
        tags=tags,
        min_age_days=min_age_days,
        max_memories=max_memories,
    )
    if len(eligible) < min_memories:
        raise ApiError(
            400,
            "insufficient_memories",
            f"At least {min_memories} eligible memories required for compaction",
        )

    group_hash = compute_group_hash(eligible)

    # Idempotency check
    existing_stmt = select(CompactionRun).where(
        CompactionRun.namespace_id == namespace_id,
        CompactionRun.group_hash == group_hash,
        CompactionRun.status == "completed",
    )
    existing_run = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing_run is not None and existing_run.summary_memory_id is not None:
        summary_mem = (
            await session.execute(
                select(Memory).where(
                    Memory.id == existing_run.summary_memory_id,
                    Memory.namespace_id == namespace_id,
                )
            )
        ).scalar_one_or_none()
        if summary_mem is not None:
            return existing_run, summary_mem, True

    try:
        result = active_summarizer.summarize(eligible)
        embedding = embed_text(f"{result.title} {result.content}")

        summary_memory = Memory(
            namespace_id=namespace_id,
            title=result.title,
            content=result.content,
            tags=result.tags,
            category=result.category,
            importance=result.importance,
            metadata_=result.metadata,
            source="compaction",
            embedding=embedding,
            is_summary=True,
        )
        session.add(summary_memory)
        await session.flush()

        await session.execute(
            text(
                "UPDATE memories SET search_vector = "
                "setweight(to_tsvector('english', :title), 'A') || "
                "setweight(to_tsvector('english', :content), 'B') "
                "WHERE id = :id"
            ).bindparams(
                title=result.title,
                content=result.content,
                id=summary_memory.id,
            )
        )

        for src in eligible:
            session.add(
                CompactionSource(
                    summary_memory_id=summary_memory.id,
                    source_memory_id=src.id,
                )
            )

        completed_at = datetime.now(UTC)
        upsert_stmt = (
            pg_insert(CompactionRun)
            .values(
                namespace_id=namespace_id,
                group_hash=group_hash,
                summary_memory_id=summary_memory.id,
                status="completed",
                source_count=len(eligible),
                completed_at=completed_at,
                error=None,
            )
            .on_conflict_do_update(
                constraint="uq_compaction_group_hash",
                set_={
                    "summary_memory_id": summary_memory.id,
                    "status": "completed",
                    "source_count": len(eligible),
                    "completed_at": completed_at,
                    "error": None,
                },
            )
            .returning(CompactionRun.id)
        )
        run_id = (await session.execute(upsert_stmt)).scalar_one()

        await session.commit()
        await session.refresh(summary_memory)
        run = (
            await session.execute(select(CompactionRun).where(CompactionRun.id == run_id))
        ).scalar_one()
        return run, summary_memory, False

    except Exception as exc:
        await session.rollback()
        failed_at = datetime.now(UTC)
        fail_stmt = (
            pg_insert(CompactionRun)
            .values(
                namespace_id=namespace_id,
                group_hash=group_hash,
                summary_memory_id=None,
                status="failed",
                source_count=len(eligible),
                completed_at=failed_at,
                error=str(exc),
            )
            .on_conflict_do_update(
                constraint="uq_compaction_group_hash",
                set_={
                    "summary_memory_id": None,
                    "status": "failed",
                    "source_count": len(eligible),
                    "completed_at": failed_at,
                    "error": str(exc),
                },
            )
        )
        await session.execute(fail_stmt)
        await session.commit()
        if isinstance(exc, ApiError):
            raise
        raise ApiError(500, "compaction_failed", f"Compaction failed: {exc}") from exc
