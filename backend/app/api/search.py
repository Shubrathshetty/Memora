"""Hybrid search API route."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.memory import MemoryResponse
from app.schemas.search import SearchRequest, SearchResponse, SearchResultItem
from app.services.auth import AuthContext, get_db_session, require_auth
from app.services.search_service import search_memories

router = APIRouter(prefix="/v1/memories", tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search_memories_endpoint(
    body: SearchRequest,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> SearchResponse:
    ranked_items = await search_memories(
        session,
        auth.namespace_id,
        body.query,
        limit=body.limit,
        mode=body.mode,
        tags=body.tags,
        category=body.category,
        min_importance=body.min_importance,
    )

    results = []
    for item in ranked_items:
        base_data = MemoryResponse.model_validate(item.memory).model_dump()
        results.append(
            SearchResultItem(
                **base_data,
                relevance_score=item.relevance_score,
                keyword_rank=item.keyword_rank,
                semantic_rank=item.semantic_rank,
            )
        )

    return SearchResponse(
        results=results,
        total=len(results),
        query=body.query,
        mode=body.mode,
    )
