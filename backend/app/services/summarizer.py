"""Summarizer protocol and deterministic extractive fallback implementation (D-009)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from app.models.memory import Memory

MAX_SUMMARY_CONTENT_CHARS = 2000
MAX_SUMMARY_TITLE_CHARS = 255
EXCERPT_CHARS = 180


@dataclass(frozen=True)
class SummarizerResult:
    title: str
    content: str
    tags: list[str]
    category: str | None
    importance: float
    metadata: dict


class Summarizer(Protocol):
    def summarize(self, memories: Sequence[Memory]) -> SummarizerResult:
        """Produce a consolidated summary from a sequence of source memories."""
        ...


class DeterministicSummarizer:
    """Deterministic extractive summarizer (no external LLM calls)."""

    def summarize(self, memories: Sequence[Memory]) -> SummarizerResult:
        if not memories:
            raise ValueError("Cannot summarize an empty list of memories")

        grouped: dict[str, list[Memory]] = defaultdict(list)
        all_tags: list[str] = []
        seen_tags: set[str] = set()

        for mem in memories:
            cat = mem.category or "general"
            grouped[cat].append(mem)
            for tag in mem.tags or []:
                if tag not in seen_tags and len(all_tags) < 20:
                    seen_tags.add(tag)
                    all_tags.append(tag)

        categories = sorted(grouped.keys())
        primary_category = categories[0] if len(categories) == 1 else "compacted"

        title_raw = f"Compacted Summary ({len(memories)} memories: {', '.join(categories)})"
        title = title_raw[:MAX_SUMMARY_TITLE_CHARS]

        lines: list[str] = []
        for cat in categories:
            lines.append(f"[{cat}]")
            for mem in grouped[cat]:
                excerpt = mem.content.strip().replace("\n", " ")
                if len(excerpt) > EXCERPT_CHARS:
                    excerpt = excerpt[: EXCERPT_CHARS - 3].rstrip() + "..."
                lines.append(f"- {mem.title}: {excerpt}")

        joined = "\n".join(lines)
        if len(joined) > MAX_SUMMARY_CONTENT_CHARS:
            joined = joined[: MAX_SUMMARY_CONTENT_CHARS - 3].rstrip() + "..."

        max_importance = max(mem.importance for mem in memories)
        importance = max(0.0, min(1.0, max_importance))

        metadata = {
            "generated_by": "deterministic-fallback",
            "source_count": len(memories),
            "source_ids": [str(mem.id) for mem in memories],
        }

        return SummarizerResult(
            title=title,
            content=joined,
            tags=all_tags,
            category=primary_category,
            importance=importance,
            metadata=metadata,
        )
