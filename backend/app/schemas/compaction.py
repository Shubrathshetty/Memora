"""Pydantic schemas for memory compaction."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.memory import MemoryResponse


class CompactionRequest(BaseModel):
    category: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(default=None, max_length=20)
    min_age_days: int = Field(default=0, ge=0, le=3650)
    min_memories: int = Field(default=2, ge=2, le=50)
    max_memories: int = Field(default=50, ge=2, le=200)


class CompactionDryRunResponse(BaseModel):
    eligible_count: int
    group_hash: str | None = None
    already_compacted: bool = False
    eligible_memories: list[MemoryResponse]


class CompactionRunAudit(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    namespace_id: uuid.UUID
    group_hash: str
    summary_memory_id: uuid.UUID | None = None
    status: str
    source_count: int
    created_at: datetime
    completed_at: datetime | None = None
    error: str | None = None


class CompactionRunResponse(BaseModel):
    run: CompactionRunAudit
    summary_memory: MemoryResponse | None = None
    idempotent_hit: bool = False
