"""BrainClient Protocol and factory -- typed interface for RAG pipeline / Brain gRPC calls."""

from typing import Protocol

from contextunity.core import ContextToken
from contextunity.core.sdk.models import SearchResult
from contextunity.core.sdk.responses import EpisodeRecord

from contextunity.router.cortex.types import JsonMetadata


class _BrainClientProtocol(Protocol):
    """Structural type matching BrainClient SDK surface used by platform tools."""

    # KnowledgeMixin
    async def search(
        self,
        tenant_id: str,
        query_text: str,
        limit: int = 5,
        source_types: list[str] | None = None,
    ) -> list[SearchResult]:
        """Perform semantic vector search over tenant knowledge base.

        Args:
            tenant_id: Tenant scope for multi-tenant isolation.
            query_text: Natural-language query for embedding similarity.
            limit: Maximum number of results to return.
            source_types: Optional filter by document source type.

        Returns:
            Ranked list of search results with content and metadata.
        """
        ...

    async def upsert(
        self,
        tenant_id: str,
        content: str,
        source_type: str,
        metadata: JsonMetadata | None = None,
        doc_id: str | None = None,
    ) -> str:
        """Insert or update a document in the tenant knowledge base.

        Args:
            tenant_id: Tenant scope for isolation.
            content: Document text to index.
            source_type: Classification tag (e.g., ``"faq"``, ``"article"``).
            metadata: Optional key-value metadata attached to the document.
            doc_id: Optional stable document ID for idempotent updates.

        Returns:
            Persisted document ID.
        """
        ...

    # MemoryMixin
    async def add_episode(
        self,
        *,
        tenant_id: str,
        user_id: str | None = None,
        content: str,
        session_id: str | None = None,
        metadata: JsonMetadata | None = None,
    ) -> str:
        """Persist a new episodic memory record.

        Returns:
            Episode ID string.
        """
        ...

    async def get_recent_episodes(
        self,
        *,
        tenant_id: str,
        user_id: str,
        limit: int = 5,
    ) -> list[EpisodeRecord]:
        """Retrieve recent episodic memories for a user.

        Returns:
            Chronologically ordered list of episode dicts.
        """
        ...

    async def get_user_facts(
        self,
        *,
        tenant_id: str,
        user_id: str,
    ) -> JsonMetadata:
        """Retrieve entity facts about a user from the knowledge graph.

        Returns:
            Dict of fact key-value pairs.
        """
        ...

    # NOTE: write_blackboard, read_blackboard, query_kg are planned SDK
    # methods (not yet in core.sdk). The corresponding executors below
    # use getattr() to call them — they'll raise AttributeError until
    # the SDK is extended. Do NOT add them here until they ship.


def _get_brain_client(tenant_id: str, access_token: ContextToken) -> _BrainClientProtocol:
    """Construct a BrainClient scoped to a specific tenant and caller token.

    Used by platform tools to obtain a tenant-isolated SDK instance
    whose gRPC calls carry the caller's ContextToken for SPOT enforcement.

    Args:
        tenant_id: Target tenant for multi-tenant isolation.
        access_token: Caller's attenuated ContextToken.

    Returns:
        A ``BrainClient`` instance satisfying ``_BrainClientProtocol``.
    """
    from contextunity.core.sdk import BrainClient

    return BrainClient(
        tenant_id=tenant_id,
        token=access_token,
    )
