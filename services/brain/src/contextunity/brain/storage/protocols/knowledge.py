"""Knowledge graph and embedding-job storage protocols."""

from __future__ import annotations

from typing import Protocol

from contextunity.core.types import JsonDict

from contextunity.brain.storage.postgres.models import (
    CellSearchResult,
    PathMatch,
    ScopePath,
)


class KnowledgeStorageProtocol(Protocol):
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
        current_only: bool = False,
        **_: object,
    ) -> list[CellSearchResult]:
        """Execute a unified search combining vector similarity and keyword search.

        Synthesizes vector distance (semantic search) and full-text indexes
        using Reciprocal Rank Fusion (RRF) or Weighted Scoring.

        Args:
            query_text: Natural language search string.
            query_vec: Dense embedding vector representing the search query.
            tenant_id: Tenant partition to query.
            candidate_k: Number of semantic matches to fetch for rank fusion. Defaults to 50.
            limit: Maximum search results to return. Defaults to 8.
            scope: Optional scoping metadata filter.
            scope_match: Exact or descendants scope matching.
            max_depth: Maximum descendant labels beyond the requested scope.
            cell_kinds: Optional canonical cell kinds to include; ``None`` searches all kinds.
            source_types: Optional list of entity/record types to include.
            user_id: Optional user filter for personalized search.
            metadata_filter: Exact metadata key/value restrictions.
            source_key_prefix: Restrict matches to source keys with this prefix.
            fusion: Scoring strategy, e.g. "weighted" or "rrf". Defaults to "weighted".
            rrf_k: Reciprocal Rank Fusion constant parameter. Defaults to 60.
            vector_weight: Weight applied to semantic similarity. Defaults to 0.8.
            text_weight: Weight applied to text match scores. Defaults to 0.2.
            current_only: Compatibility flag; both current backends always
                exclude superseded source revisions.
            _: Extra backend-specific search options.

        Returns:
            A list of matched documents/records sorted by combined rank.
        """
        ...

    async def enqueue_embedding_job(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        content_hash: str,
        profile: str,
        max_pending: int,
    ) -> JsonDict: ...

    async def claim_embedding_jobs(
        self, *, tenant_id: str, limit: int, lease_seconds: int
    ) -> list[JsonDict]: ...

    async def complete_embedding_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        lease_id: str,
        vector: list[float],
    ) -> JsonDict: ...

    async def restore_cell_embedding(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        vector: list[float],
    ) -> None:
        """Restore an archived vector for an existing canonical BrainCell."""
        ...

    async def fail_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict: ...

    async def terminal_fail_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict: ...

    async def get_embedding_status(
        self, *, tenant_id: str, cell_id: str, content_hash: str | None, profile: str
    ) -> JsonDict: ...

    async def get_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str
    ) -> JsonDict | None: ...

    async def mark_embedding_skipped(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> JsonDict: ...
