"""Namespace statistics API route."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey
from app.models.compaction import CompactionRun
from app.models.memory import Memory
from app.models.pointer import MemoryPointer
from app.schemas.stats import NamespaceStatsResponse
from app.services.auth import AuthContext, get_db_session, require_auth

router = APIRouter(prefix="/v1/stats", tags=["stats"])


@router.get("", response_model=NamespaceStatsResponse)
async def get_namespace_stats(
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> NamespaceStatsResponse:
    now = datetime.now(UTC)
    ns_id = auth.namespace_id

    active_mem_filter = [
        Memory.namespace_id == ns_id,
        (Memory.expires_at.is_(None)) | (Memory.expires_at > now),
    ]

    total_memories = (
        await session.execute(select(func.count()).select_from(Memory).where(*active_mem_filter))
    ).scalar() or 0

    summary_memories = (
        await session.execute(
            select(func.count())
            .select_from(Memory)
            .where(*active_mem_filter, Memory.is_summary.is_(True))
        )
    ).scalar() or 0

    active_pointers = (
        await session.execute(
            select(func.count())
            .select_from(MemoryPointer)
            .where(
                MemoryPointer.namespace_id == ns_id,
                MemoryPointer.expires_at > now,
            )
        )
    ).scalar() or 0

    active_api_keys = (
        await session.execute(
            select(func.count())
            .select_from(ApiKey)
            .where(
                ApiKey.namespace_id == ns_id,
                ApiKey.is_revoked.is_(False),
                (ApiKey.expires_at.is_(None)) | (ApiKey.expires_at > now),
            )
        )
    ).scalar() or 0

    completed_compaction_runs = (
        await session.execute(
            select(func.count())
            .select_from(CompactionRun)
            .where(
                CompactionRun.namespace_id == ns_id,
                CompactionRun.status == "completed",
            )
        )
    ).scalar() or 0

    invalidated_compaction_runs = (
        await session.execute(
            select(func.count())
            .select_from(CompactionRun)
            .where(
                CompactionRun.namespace_id == ns_id,
                CompactionRun.status == "invalidated",
            )
        )
    ).scalar() or 0

    return NamespaceStatsResponse(
        namespace_id=ns_id,
        total_memories=total_memories,
        summary_memories=summary_memories,
        active_pointers=active_pointers,
        active_api_keys=active_api_keys,
        completed_compaction_runs=completed_compaction_runs,
        invalidated_compaction_runs=invalidated_compaction_runs,
    )
