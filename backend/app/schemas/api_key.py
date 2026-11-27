import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ApiKeyCreate(BaseModel):
    expires_at: datetime | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ApiKeyCreatedResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    namespace_id: uuid.UUID
    key: str
    key_prefix: str
    expires_at: datetime | None = None
    created_at: datetime


class ApiKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    namespace_id: uuid.UUID
    key_prefix: str
    is_revoked: bool
    expires_at: datetime | None = None
    created_at: datetime
    last_used_at: datetime | None = None


class ApiKeyRevokeResponse(BaseModel):
    id: uuid.UUID
    namespace_id: uuid.UUID
    is_revoked: bool


class SessionCreateRequest(BaseModel):
    api_key: str = Field(min_length=1)


class SessionResponse(BaseModel):
    namespace_id: uuid.UUID
    key_id: uuid.UUID
    expires_at: datetime
