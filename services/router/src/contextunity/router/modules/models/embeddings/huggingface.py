"""HuggingFace embeddings provider.
This implementation is intentionally minimal:
- `hf/sentence-transformers` is registered as the key
- the optional dependency is not installed by default
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from contextunity.router.core import RouterConfig

from ..base import BaseEmbeddings
from ..registry import model_registry

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer  # type: ignore


@model_registry.register_embeddings("hf", "sentence-transformers")
class HuggingFaceEmbeddings(BaseEmbeddings):
    """HuggingFace Sentence Transformers embeddings provider."""

    _model: "SentenceTransformer | None"
    _model_name: str

    def __init__(self, config: RouterConfig, *, model_name: str | None = None, **_: object) -> None:
        """Store *config* and resolve *model_name* (default: ``all-mpnet-base-v2``)."""
        self._cfg = config
        self._model = None
        self._model_name = (model_name or "").strip() or "all-mpnet-base-v2"

    async def embed_query(self, text: str) -> list[float]:
        """Return the embedding vector for a single query string."""
        if not text:
            return []
        model = self._ensure_model()
        loop = asyncio.get_event_loop()
        vec = await loop.run_in_executor(None, lambda: model.encode([text])[0])
        return [float(x) for x in vec.tolist()]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Return embedding vectors for a batch of documents."""
        if not texts:
            return []
        model = self._ensure_model()
        loop = asyncio.get_event_loop()
        vecs = await loop.run_in_executor(None, lambda: model.encode(texts))
        return [[float(x) for x in v.tolist()] for v in vecs]

    def _ensure_model(self) -> "SentenceTransformer":
        """Lazy-load the ``SentenceTransformer`` model; raises ``ImportError`` if the optional dependency is missing."""
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except ImportError as e:
            raise ImportError(
                "SentenceTransformers requires `contextunity.router[hf-embeddings]`."
            ) from e
        self._model = SentenceTransformer(self._model_name)
        return self._model


__all__ = ["HuggingFaceEmbeddings"]
