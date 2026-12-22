"""Pydantic schemas for namespace statistics."""

from __future__ import annotations

import uuid

from pydantic import BaseModel


class NamespaceStatsResponse(BaseModel):
    namespace_id: uuid.UUID
    total_memories: int
    summary_memories: int
    active_pointers: int
    active_api_keys: int
    completed_compaction_runs: int
    invalidated_compaction_runs: int
