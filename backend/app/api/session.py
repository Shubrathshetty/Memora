from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.api_key import SessionCreateRequest, SessionResponse
from app.services.auth import (
    SESSION_COOKIE_NAME,
    AuthContext,
    compute_session_expiry,
    get_db_session,
    require_auth,
    sign_session_token,
    validate_api_key,
)

router = APIRouter(prefix="/v1/session", tags=["session"])


@router.post("", response_model=SessionResponse)
async def create_session(
    payload: SessionCreateRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    api_key = await validate_api_key(session, payload.api_key.strip())
    settings = request.app.state.settings
    expires_at = compute_session_expiry(settings.session_ttl_seconds)
    token = sign_session_token(
        namespace_id=api_key.namespace_id,
        key_id=api_key.id,
        secret=settings.session_secret_key,
        expires_at=expires_at,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="strict",
        secure=settings.is_production,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    return SessionResponse(
        namespace_id=api_key.namespace_id,
        key_id=api_key.id,
        expires_at=expires_at,
    )


@router.delete("")
async def delete_session(
    request: Request,
    response: Response,
    _auth: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    settings = request.app.state.settings
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        samesite="strict",
        secure=settings.is_production,
        path="/",
    )
    return {"status": "ok"}
