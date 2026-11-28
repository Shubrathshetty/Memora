"""Compaction API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.compaction import (
    CompactionDryRunResponse,
    CompactionRequest,
    CompactionRunAudit,
    CompactionRunResponse,
)
from app.schemas.memory import MemoryResponse
from app.services.auth import AuthContext, get_db_session, require_auth
from app.services.compaction_service import (
    dry_run_compaction,
    list_compaction_runs,
    run_compaction,
)

router = APIRouter(prefix="/v1/compaction", tags=["compaction"])


@router.post("/dry-run", response_model=CompactionDryRunResponse)
async def dry_run_endpoint(
    body: CompactionRequest | None = None,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> CompactionDryRunResponse:
    req = body or CompactionRequest()
    eligible, group_hash, already_compacted = await dry_run_compaction(
        session,
        auth.namespace_id,
        category=req.category,
        tags=req.tags,
        min_age_days=req.min_age_days,
        min_memories=req.min_memories,
        max_memories=req.max_memories,
    )
    return CompactionDryRunResponse(
        eligible_count=len(eligible),
        group_hash=group_hash,
        already_compacted=already_compacted,
        eligible_memories=[MemoryResponse.model_validate(m) for m in eligible],
    )


@router.post("/run", response_model=CompactionRunResponse)
async def run_compaction_endpoint(
    body: CompactionRequest | None = None,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> CompactionRunResponse:
    req = body or CompactionRequest()
    run, summary_memory, idempotent_hit = await run_compaction(
        session,
        auth.namespace_id,
        category=req.category,
        tags=req.tags,
        min_age_days=req.min_age_days,
        min_memories=req.min_memories,
        max_memories=req.max_memories,
    )
    return CompactionRunResponse(
        run=CompactionRunAudit.model_validate(run),
        summary_memory=MemoryResponse.model_validate(summary_memory),
        idempotent_hit=idempotent_hit,
    )


@router.get("/runs", response_model=list[CompactionRunAudit])
async def list_compaction_runs_endpoint(
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[CompactionRunAudit]:
    runs = await list_compaction_runs(
        session,
        auth.namespace_id,
        limit=limit,
        offset=offset,
    )
    return [CompactionRunAudit.model_validate(r) for r in runs]
