"""Hybrid search service: keyword (tsvector + GIN), semantic (pgvector), RRF (k=60)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import func, select

from app.models.memory import Memory
from app.services.embedding import embed_text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

RRF_K = 60
CANDIDATE_POOL_SIZE = 50
IMPORTANCE_BOOST_MAX_RATIO = 0.10


@dataclass
class RankedMemory:
    memory: Memory
    relevance_score: float
    keyword_rank: int | None = None
    semantic_rank: int | None = None


def _base_filters(
    namespace_id: uuid.UUID,
    *,
    tags: list[str] | None = None,
    category: str | None = None,
    min_importance: float | None = None,
) -> list:
    now = datetime.now(UTC)
    filters = [
        Memory.namespace_id == namespace_id,
        (Memory.expires_at.is_(None)) | (Memory.expires_at > now),
    ]
    if category is not None:
        filters.append(Memory.category == category)
    if tags:
        filters.append(Memory.tags.overlap(tags))
    if min_importance is not None:
        filters.append(Memory.importance >= min_importance)
    return filters


async def keyword_search(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    query: str,
    *,
    limit: int = CANDIDATE_POOL_SIZE,
    tags: list[str] | None = None,
    category: str | None = None,
    min_importance: float | None = None,
) -> list[Memory]:
    """Retrieve top candidates using PostgreSQL full-text search (tsvector + plainto_tsquery)."""
    ts_query = func.plainto_tsquery("english", query)
    ts_rank = func.ts_rank(Memory.search_vector, ts_query)
    filters = _base_filters(
        namespace_id,
        tags=tags,
        category=category,
        min_importance=min_importance,
    )
    filters.append(Memory.search_vector.op("@@")(ts_query))

    stmt = (
        select(Memory)
        .where(*filters)
        .order_by(ts_rank.desc(), Memory.importance.desc(), Memory.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def semantic_search(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    query: str,
    *,
    limit: int = CANDIDATE_POOL_SIZE,
    tags: list[str] | None = None,
    category: str | None = None,
    min_importance: float | None = None,
) -> list[Memory]:
    """Retrieve top candidates using pgvector cosine distance."""
    query_embedding = embed_text(query)
    distance = Memory.embedding.cosine_distance(query_embedding)
    filters = _base_filters(
        namespace_id,
        tags=tags,
        category=category,
        min_importance=min_importance,
    )
    filters.append(Memory.embedding.is_not(None))

    stmt = (
        select(Memory)
        .where(*filters)
        .order_by(distance.asc(), Memory.importance.desc(), Memory.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


def _score_with_importance_boost(base_score: float, importance: float) -> float:
    """Apply importance tie-breaking boost capped at 10% of the fused score."""
    clamped_importance = max(0.0, min(1.0, importance))
    return base_score * (1.0 + IMPORTANCE_BOOST_MAX_RATIO * clamped_importance)


async def search_memories(
    session: AsyncSession,
    namespace_id: uuid.UUID,
    query: str,
    *,
    limit: int = 10,
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid",
    tags: list[str] | None = None,
    category: str | None = None,
    min_importance: float | None = None,
) -> list[RankedMemory]:
    """Run keyword, semantic, or hybrid (RRF k=60) search within a namespace."""
    kw_results: list[Memory] = []
    sem_results: list[Memory] = []

    if mode in {"hybrid", "keyword"}:
        kw_results = await keyword_search(
            session,
            namespace_id,
            query,
            limit=CANDIDATE_POOL_SIZE,
            tags=tags,
            category=category,
            min_importance=min_importance,
        )

    if mode in {"hybrid", "semantic"}:
        sem_results = await semantic_search(
            session,
            namespace_id,
            query,
            limit=CANDIDATE_POOL_SIZE,
            tags=tags,
            category=category,
            min_importance=min_importance,
        )

    memories_by_id: dict[uuid.UUID, Memory] = {}
    kw_ranks: dict[uuid.UUID, int] = {}
    sem_ranks: dict[uuid.UUID, int] = {}

    for rank, mem in enumerate(kw_results, start=1):
        memories_by_id[mem.id] = mem
        kw_ranks[mem.id] = rank

    for rank, mem in enumerate(sem_results, start=1):
        memories_by_id[mem.id] = mem
        sem_ranks[mem.id] = rank

    ranked: list[RankedMemory] = []
    for mem_id, mem in memories_by_id.items():
        kw_rank = kw_ranks.get(mem_id)
        sem_rank = sem_ranks.get(mem_id)

        rrf_score = 0.0
        if kw_rank is not None:
            rrf_score += 1.0 / (RRF_K + kw_rank)
        if sem_rank is not None:
            rrf_score += 1.0 / (RRF_K + sem_rank)

        final_score = _score_with_importance_boost(rrf_score, mem.importance)
        ranked.append(
            RankedMemory(
                memory=mem,
                relevance_score=final_score,
                keyword_rank=kw_rank,
                semantic_rank=sem_rank,
            )
        )

    ranked.sort(key=lambda item: item.relevance_score, reverse=True)
    return ranked[:limit]
