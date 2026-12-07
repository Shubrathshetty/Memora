"""Pointer API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.pointer import PointerCreate, PointerResponse
from app.services.auth import AuthContext, get_db_session, require_auth
from app.services.pointer_service import (
    create_pointer,
    decode_pointer_payload,
    delete_pointer,
    get_pointer,
    list_pointers,
)

router = APIRouter(prefix="/v1/pointers", tags=["pointers"])


@router.post("", status_code=201, response_model=PointerResponse)
async def create_pointer_endpoint(
    body: PointerCreate,
    request: Request,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> PointerResponse:
    settings = request.app.state.settings
    raw_bytes = decode_pointer_payload(body.content, is_base64=body.is_base64)
    ttl = body.ttl_seconds if body.ttl_seconds is not None else settings.default_pointer_ttl_seconds
    pointer = await create_pointer(
        session,
        auth.namespace_id,
        raw_bytes=raw_bytes,
        content_type=body.content_type,
        ttl_seconds=ttl,
        max_bytes=settings.max_pointer_bytes,
    )
    return PointerResponse.model_validate(pointer)


@router.get("", response_model=list[PointerResponse])
async def list_pointers_endpoint(
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[PointerResponse]:
    pointers = await list_pointers(session, auth.namespace_id, limit=limit, offset=offset)
    return [PointerResponse.model_validate(p) for p in pointers]


@router.get("/{pointer_id}", response_model=None)
async def get_pointer_endpoint(
    pointer_id: str,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    pointer = await get_pointer(session, pointer_id, auth.namespace_id)
    return Response(content=pointer.content, media_type=pointer.content_type)


@router.delete("/{pointer_id}", response_model=None)
async def delete_pointer_endpoint(
    pointer_id: str,
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    await delete_pointer(session, pointer_id, auth.namespace_id)
    return Response(status_code=204)
