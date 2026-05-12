"""BrainClient Protocol and factory."""

from typing import Protocol

from contextunity.core import ContextToken
from contextunity.core.sdk.models import SearchResult

from contextunity.router.cortex.types import JsonMetadata

# Episode record: dict with id, content, metadata, created_at
EpisodeRecord = dict[str, object]


class _BrainClientProtocol(Protocol):
    """Structural type matching BrainClient SDK surface used by platform tools."""

    # KnowledgeMixin
    async def search(
        self,
        tenant_id: str,
        query_text: str,
        limit: int = 5,
        source_types: list[str] | None = None,
    ) -> list[SearchResult]: ...

    async def upsert(
        self,
        tenant_id: str,
        content: str,
        source_type: str,
        metadata: JsonMetadata | None = None,
        doc_id: str | None = None,
    ) -> str: ...

    # MemoryMixin
    async def add_episode(
        self,
        *,
        tenant_id: str,
        user_id: str | None = None,
        content: str,
        session_id: str | None = None,
        metadata: JsonMetadata | None = None,
    ) -> str: ...

    async def get_recent_episodes(
        self,
        *,
        tenant_id: str,
        user_id: str,
        limit: int = 5,
    ) -> list[EpisodeRecord]: ...

    async def get_user_facts(
        self,
        *,
        tenant_id: str,
        user_id: str,
    ) -> JsonMetadata: ...

    # NOTE: write_blackboard, read_blackboard, query_kg are planned SDK
    # methods (not yet in core.sdk). The corresponding executors below
    # use getattr() to call them — they'll raise AttributeError until
    # the SDK is extended. Do NOT add them here until they ship.


def _get_brain_client(tenant_id: str, access_token: ContextToken) -> _BrainClientProtocol:
    """Get BrainClient for a specific tenant using the caller token."""
    from contextunity.core.sdk import BrainClient

    return BrainClient(
        tenant_id=tenant_id,
        token=access_token,
    )
