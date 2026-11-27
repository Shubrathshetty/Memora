import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.error_handler import ApiError
from app.models.api_key import ApiKey
from app.schemas.api_key import ApiKeyResponse, ApiKeyRevokeResponse
from app.services.auth import AuthContext, get_db_session, require_admin_or_auth, require_auth

router = APIRouter(prefix="/v1/keys", tags=["keys"])


@router.get("", response_model=list[ApiKeyResponse])
async def list_keys(
    auth: AuthContext = Depends(require_auth),
    session: AsyncSession = Depends(get_db_session),
) -> list[ApiKey]:
    stmt = (
        select(ApiKey)
        .where(ApiKey.namespace_id == auth.namespace_id)
        .order_by(ApiKey.created_at.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.post("/{key_id}/revoke", response_model=ApiKeyRevokeResponse)
async def revoke_key(
    key_id: uuid.UUID,
    auth: AuthContext | None = Depends(require_admin_or_auth),
    session: AsyncSession = Depends(get_db_session),
) -> ApiKeyRevokeResponse:
    stmt = select(ApiKey).where(ApiKey.id == key_id)
    if auth is not None:
        stmt = stmt.where(ApiKey.namespace_id == auth.namespace_id)

    result = await session.execute(stmt)
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise ApiError(404, "not_found", "API key not found")

    api_key.is_revoked = True
    await session.commit()
    await session.refresh(api_key)

    return ApiKeyRevokeResponse(
        id=api_key.id,
        namespace_id=api_key.namespace_id,
        is_revoked=api_key.is_revoked,
    )
