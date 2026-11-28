"""Memory CRUD API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.memory import (
    MemoryCreate,
    MemoryListResponse,
    MemoryResponse,
    MemoryUpdate,
)
from app.services.auth import AuthContext, get_db_session, require_auth
from app.services.memory_service import (
    create_memory,
    delete_memory,
    get_memory,
    list_memories,
    update_memory,
)

router = APIRouter(prefix="/v1/memories", tags=["memories"])


@router.post("", status_code=201, response_model=MemoryResponse)
async def create_memory_endpoint(
    body: MemoryCreate,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryResponse:
    memory = await create_memory(
        session,
        auth.namespace_id,
        title=body.title,
        content=body.content,
        tags=body.tags,
        category=body.category,
        importance=body.importance,
        metadata=body.metadata,
        source=body.source,
        expires_at=body.expires_at,
    )
    return MemoryResponse.model_validate(memory)


@router.get("", response_model=MemoryListResponse)
async def list_memories_endpoint(
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    category: str | None = Query(default=None),
    tags: list[str] | None = Query(default=None),
) -> MemoryListResponse:
    items, total = await list_memories(
        session,
        auth.namespace_id,
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_order=sort_order,
        category=category,
        tags=tags,
    )
    return MemoryListResponse(
        items=[MemoryResponse.model_validate(m) for m in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{memory_id}", response_model=MemoryResponse)
async def get_memory_endpoint(
    memory_id: uuid.UUID,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryResponse:
    memory = await get_memory(session, memory_id, auth.namespace_id)
    return MemoryResponse.model_validate(memory)


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory_endpoint(
    memory_id: uuid.UUID,
    body: MemoryUpdate,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryResponse:
    # Build kwargs with sentinel for unset fields
    kwargs: dict = {}
    if body.title is not None:
        kwargs["title"] = body.title
    if body.content is not None:
        kwargs["content"] = body.content
    if body.tags is not None:
        kwargs["tags"] = body.tags
    if body.category is not None:
        kwargs["category"] = body.category
    elif "category" in body.model_fields_set:
        kwargs["category"] = None
    if body.importance is not None:
        kwargs["importance"] = body.importance
    if body.metadata is not None:
        kwargs["metadata"] = body.metadata
    elif "metadata" in body.model_fields_set:
        kwargs["metadata"] = None
    if body.source is not None:
        kwargs["source"] = body.source
    elif "source" in body.model_fields_set:
        kwargs["source"] = None
    if body.expires_at is not None:
        kwargs["expires_at"] = body.expires_at
    elif "expires_at" in body.model_fields_set:
        kwargs["expires_at"] = None

    memory = await update_memory(
        session,
        memory_id,
        auth.namespace_id,
        **kwargs,
    )
    return MemoryResponse.model_validate(memory)


@router.delete("/{memory_id}", response_model=None)
async def delete_memory_endpoint(
    memory_id: uuid.UUID,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    await delete_memory(session, memory_id, auth.namespace_id)
    return Response(status_code=204)
