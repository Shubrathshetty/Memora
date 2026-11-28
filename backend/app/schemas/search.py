"""Pydantic schemas for hybrid search."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.memory import MemoryResponse


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=10, ge=1, le=20)
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid"
    tags: list[str] | None = Field(default=None, max_length=20)
    category: str | None = Field(default=None, max_length=100)
    min_importance: float | None = Field(default=None, ge=0.0, le=1.0)


class SearchResultItem(MemoryResponse):
    relevance_score: float
    keyword_rank: int | None = None
    semantic_rank: int | None = None


class SearchResponse(BaseModel):
    results: list[SearchResultItem]
    total: int
    query: str
    mode: str
