"""Pydantic schemas for short-lived binary/text pointers."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PointerCreate(BaseModel):
    content: str = Field(min_length=1)
    content_type: str = Field(default="text/plain", min_length=1, max_length=100)
    ttl_seconds: int | None = Field(default=None, ge=1, le=2_592_000)
    is_base64: bool = False


class PointerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    namespace_id: uuid.UUID
    content_type: str
    content_size: int
    created_at: datetime
    expires_at: datetime
