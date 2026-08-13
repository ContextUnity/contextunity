"""PostgreSQL storage models using Pydantic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from contextunity.core.types import JsonDict
from pydantic import BaseModel, Field

type PathMatch = Literal["exact", "descendants"]


class ScopePath(BaseModel):
    """Hierarchical memory scope using ltree-compatible path."""

    path: str = Field(..., description="ltree path, e.g. 'book.chapter_03'")


class StoredCell(BaseModel):
    """Storage projection for one BrainCell returned by internal search."""

    id: str
    content: str
    embedding: list[float] | None = None
    cell_kind: str = "concept"
    source_type: str | None = None
    source_ref: str | None = None
    scope_path: str | None = None
    metadata: JsonDict = Field(default_factory=dict)
    title: str | None = None
    keywords_text: str | None = None
    content_hash: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: str = "tenant"
    tenant_id: str | None = None
    user_id: str | None = None


class CellSearchResult(BaseModel):
    """Result from hybrid search."""

    node: StoredCell
    score: float
    vector_score: float | None = None
    text_score: float | None = None
    connected_nodes: list[StoredCell] = Field(default_factory=list)


class BrainStorageInterface(ABC):
    """Abstract interface for knowledge storage."""

    @abstractmethod
    async def hybrid_search(
        self,
        *,
        query_text: str,
        query_vec: list[float],
        tenant_id: str,
        candidate_k: int = 50,
        limit: int = 8,
        scope: ScopePath | None = None,
        scope_match: PathMatch = "descendants",
        max_depth: int | None = None,
        cell_kinds: list[str] | None = None,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        metadata_filter: dict[str, str] | None = None,
        source_key_prefix: str | None = None,
        fusion: str = "weighted",
        rrf_k: int = 60,
        vector_weight: float = 0.8,
        text_weight: float = 0.2,
    ) -> list[CellSearchResult]:
        """Perform hybrid (semantic + keyword) search over the vector storage.

        Returns:
            List of internal BrainCell search results.
        """


__all__ = [
    "ScopePath",
    "StoredCell",
    "CellSearchResult",
    "BrainStorageInterface",
]
