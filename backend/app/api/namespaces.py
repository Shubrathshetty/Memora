import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.error_handler import ApiError
from app.models.api_key import ApiKey
from app.models.namespace import Namespace
from app.schemas.api_key import ApiKeyCreate, ApiKeyCreatedResponse
from app.schemas.namespace import NamespaceCreate, NamespaceResponse
from app.services.auth import generate_api_key, get_db_session, require_admin

router = APIRouter(prefix="/v1/namespaces", tags=["namespaces"])


@router.post(
    "",
    response_model=NamespaceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def create_namespace(
    payload: NamespaceCreate,
    session: AsyncSession = Depends(get_db_session),
) -> Namespace:
    namespace = Namespace(name=payload.name.strip())
    session.add(namespace)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ApiError(409, "conflict", f"Namespace '{payload.name}' already exists") from exc
    await session.refresh(namespace)
    return namespace


@router.post(
    "/{namespace_id}/keys",
    response_model=ApiKeyCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def create_api_key(
    namespace_id: uuid.UUID,
    payload: ApiKeyCreate | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> ApiKeyCreatedResponse:
    result = await session.execute(select(Namespace).where(Namespace.id == namespace_id))
    namespace = result.scalar_one_or_none()
    if namespace is None:
        raise ApiError(404, "not_found", "Namespace not found")

    expires_at: datetime | None = None
    if payload is not None:
        if payload.expires_at is not None:
            expires_at = payload.expires_at
        elif payload.expires_in_days is not None:
            expires_at = datetime.now(UTC) + timedelta(days=payload.expires_in_days)

    raw_key, key_hash, key_prefix = generate_api_key()
    api_key = ApiKey(
        namespace_id=namespace.id,
        key_hash=key_hash,
        key_prefix=key_prefix,
        expires_at=expires_at,
    )
    session.add(api_key)
    await session.commit()
    await session.refresh(api_key)

    return ApiKeyCreatedResponse(
        id=api_key.id,
        namespace_id=api_key.namespace_id,
        key=raw_key,
        key_prefix=api_key.key_prefix,
        expires_at=api_key.expires_at,
        created_at=api_key.created_at,
    )
