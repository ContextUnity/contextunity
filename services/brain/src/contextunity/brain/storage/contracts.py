"""Canonical storage protocol for Brain backends.

Defines the handler-facing contract that both PostgresKnowledgeStore and
SqliteVecStorageBackend must satisfy.  Derived from actual ``self.storage.*``
calls in ``services/brain/src/contextunity/brain/service/handlers/``.

Start broad (``Any``), tighten to domain models as parity tests land.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class KnowledgeStoreProtocol(Protocol):
    """Minimum storage interface consumed by Brain gRPC handlers.

    Every method listed here is called by at least one handler mixin.
    Backends that do not support an operation must raise a typed error
    (e.g. ``UnsupportedLocalModeError``), never return silent empty success.
    """

    # ── Schema lifecycle ──────────────────────────────────────────

    async def ensure_schema(
        self, *, include_commerce: bool = False, vector_dim: int = 1536
    ) -> None: ...

    # ── Blackboard (Flat Memory) ──────────────────────────────────
    # Handler: BlackboardHandlersMixin

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]: ...

    async def read_blackboard(
        self,
        *,
        ids: list[str],
        tenant_id: str,
    ) -> list[dict[str, Any]]: ...

    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int: ...

    # ── Traces ────────────────────────────────────────────────────
    # Handler: TraceHandlersMixin

    async def log_trace(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        session_id: str | None = None,
        user_id: str | None = None,
        graph_name: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        token_usage: dict[str, Any] | None = None,
        timing_ms: int | None = None,
        security_flags: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance: list[str] | None = None,
    ) -> str: ...

    async def get_traces(
        self,
        *,
        tenant_id: str,
        user_id: str | None = None,
        agent_id: str | None = None,
        session_id: str | None = None,
        limit: int = 20,
        since: str | None = None,
    ) -> list[dict[str, Any]]: ...

    # ── Taxonomy ──────────────────────────────────────────────────
    # Handler: TaxonomyHandlersMixin

    async def upsert_taxonomy(
        self,
        *,
        tenant_id: str,
        domain: str,
        name: str,
        path: str,
        keywords: list[str],
        metadata: dict[str, Any] | None = None,
    ) -> None: ...

    async def get_all_taxonomy(
        self, *, tenant_id: str, domain: str | None = None
    ) -> list[dict[str, Any]]: ...

    # ── Knowledge Graph ───────────────────────────────────────────
    # Handler: KnowledgeHandlersMixin

    async def upsert_graph(
        self,
        nodes: list[Any],
        edges: list[Any],
        *,
        tenant_id: str,
        user_id: str | None = None,
    ) -> None: ...

    async def graph_search(
        self,
        *,
        tenant_id: str,
        user_id: str | None = None,
        entrypoint_ids: list[str],
        max_hops: int = 2,
        allowed_relations: list[str] | None = None,
        max_results: int = 200,
    ) -> dict[str, Any]: ...

    async def hybrid_search(
        self,
        *,
        query_text: str,
        query_vec: list[float],
        tenant_id: str,
        candidate_k: int = 50,
        limit: int = 8,
        scope: Any | None = None,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        fusion: str = "weighted",
        rrf_k: int = 60,
        vector_weight: float = 0.8,
        text_weight: float = 0.2,
        **_: Any,
    ) -> list[Any]: ...

    # ── Episodic Memory ───────────────────────────────────────────
    # Handler: MemoryHandlersMixin

    async def add_episode(
        self,
        *,
        id: str,
        user_id: str,
        content: str,
        tenant_id: str,
        embedding: list[float] | None = None,
        metadata: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> None: ...

    async def get_recent_episodes(
        self, *, user_id: str, tenant_id: str, limit: int = 5
    ) -> list[dict[str, Any]]: ...

    async def count_episodes(self, *, tenant_id: str) -> dict[str, Any]: ...

    async def get_old_episodes(
        self,
        *,
        tenant_id: str,
        older_than_days: int = 30,
        limit: int = 100,
    ) -> list[dict[str, Any]]: ...

    async def delete_old_episodes(
        self,
        *,
        tenant_id: str,
        older_than_days: int = 30,
        episode_ids: list[str] | None = None,
    ) -> int: ...

    # ── User Facts ────────────────────────────────────────────────
    # Handler: MemoryHandlersMixin

    async def upsert_fact(
        self,
        *,
        user_id: str,
        tenant_id: str,
        key: str,
        value: Any,
        confidence: float = 1.0,
        source_id: str | None = None,
    ) -> None: ...

    async def get_user_facts(self, *, user_id: str, tenant_id: str) -> list[dict[str, Any]]: ...


__all__ = ["KnowledgeStoreProtocol"]
