import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MemoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    category: str | None = Field(default=None, max_length=100)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    metadata: dict | None = Field(default_factory=dict)
    source: str | None = Field(default=None, max_length=500)
    expires_at: datetime | None = None


class MemoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=2000)
    tags: list[str] | None = Field(default=None, max_length=20)
    category: str | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict | None = None
    source: str | None = Field(default=None, max_length=500)
    expires_at: datetime | None = None


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    namespace_id: uuid.UUID
    title: str
    content: str
    tags: list[str]
    category: str | None = None
    importance: float
    metadata: dict | None = Field(default=None, validation_alias="metadata_")
    source: str | None = None
    is_summary: bool
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class MemoryListResponse(BaseModel):
    items: list[MemoryResponse]
    total: int
    limit: int
    offset: int
