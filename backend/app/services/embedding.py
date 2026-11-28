"""Embedding service wrapping fastembed for 384-dim sentence embeddings."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger(__name__)

_model = None


def _get_model():
    global _model
    if _model is None:
        from fastembed import TextEmbedding

        logger.info("Loading fastembed model BAAI/bge-small-en-v1.5 ...")
        _model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
        logger.info("fastembed model loaded.")
    return _model


def load_model() -> None:
    """Preload the fastembed model (called at application startup)."""
    _get_model()


def embed_text(text: str) -> list[float]:
    """Generate a 384-dim embedding for a single text string."""
    model = _get_model()
    embeddings = list(model.embed([text]))
    return embeddings[0].tolist()


def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Generate 384-dim embeddings for a batch of text strings."""
    model = _get_model()
    return [e.tolist() for e in model.embed(list(texts))]
