"""BrainClient Protocol and factory -- typed interface for RAG pipeline / Brain gRPC calls."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from contextunity.core import ContextToken
from contextunity.core.sdk.conversation import (
    ConversationAppendReceipt,
    ConversationKind,
    ConversationProjection,
    ConversationRecord,
    ConversationRole,
)
from contextunity.core.sdk.models import (
    CellSearchResult,
    CellSearchResultSet,
    ScopeMatch,
)
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import (
    DebugCase,
    DebugCaseQuery,
    FaultOccurrence,
    RecoveryEvidence,
)


class BrainClientProtocol(Protocol):
    """Structural type matching BrainClient SDK surface used by platform tools."""

    # KnowledgeMixin
    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int = 5,
        source_types: list[str] | None = None,
        user_id: str | None = None,
    ) -> list[CellSearchResult]:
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

    async def search_cells_with_policy(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int = 5,
        source_types: list[str] | None = None,
        user_id: str | None = None,
        scope_path: str | None = None,
        scope_match: ScopeMatch | None = None,
        max_depth: int | None = None,
    ) -> CellSearchResultSet:
        """Perform canonical search and retain Brain-owned scope-policy evidence."""
        ...

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        """Report one immutable UDB occurrence."""
        ...

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        """Report one comparable UDB recovery exposure."""
        ...

    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]:
        """Read bounded active UDB cases for a secured control decision."""
        ...

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]:
        """Read bounded recurring UDB cases for a secured control decision."""
        ...

    async def ingest_document(
        self,
        *,
        tenant_id: str,
        content: str,
        source_type: str,
        metadata: JsonDict | None = None,
    ) -> str:
        """Insert or update a document in the tenant knowledge base.

        Args:
            tenant_id: Tenant scope for isolation.
            content: Document text to index.
            source_type: Classification tag (e.g., ``"faq"``, ``"article"``).
            metadata: Optional key-value metadata attached to the document.

        Returns:
            Persisted document ID.
        """
        ...

    # MemoryMixin
    async def append_conversation_record(
        self,
        *,
        record_id: UUID,
        tenant_id: str,
        user_id: str,
        session_id: str | None,
        role: ConversationRole,
        kind: ConversationKind,
        content: str,
        content_hash: str,
        source_hash: str,
        graph_run_id: UUID | None,
        idempotency_key: str,
        metadata: JsonDict | None = None,
    ) -> ConversationAppendReceipt:
        """Persist a new conversation history memory record.

        Returns:
            Conversation Record ID string.
        """
        ...

    async def query_conversation_history(
        self,
        *,
        tenant_id: str,
        projection: ConversationProjection,
        user_id: str | None = None,
        session_id: str | None = None,
        graph_run_id: UUID | None = None,
        older_than_days: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ConversationRecord]:
        """Retrieve recent conversation history memories for a user.

        Returns:
            Chronologically ordered list of conversation_record dicts.
        """
        ...

    async def upsert_cell(
        self,
        *,
        cell_kind: str,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str = "manual",
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: str = "tenant",
    ) -> ContextUnitPayload:
        """Upsert a canonical BrainCell."""
        ...

    async def query_cells(
        self,
        *,
        tenant_id: str | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        user_id: str | None = None,
    ) -> list[ContextUnitPayload]:
        """Query canonical BrainCells."""
        ...

    async def get_cell(
        self,
        *,
        cell_id: str,
        tenant_id: str | None = None,
        user_id: str | None = None,
    ) -> ContextUnitPayload | None:
        """Retrieve one BrainCell by id."""
        ...

    async def enqueue_cell_embedding(
        self,
        *,
        tenant_id: str,
        cell_id: str,
        content_hash: str,
    ) -> ContextUnitPayload:
        """Durably enqueue one current cell hash for Brain-owned generation."""
        ...

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: ContextUnitPayload,
        metadata: JsonDict | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> ContextUnitPayload:
        """Write a Blackboard record for pass-by-reference between graph nodes.

        Returns:
            Service response payload: ``{id, scope_path, created_at}``.
        """
        ...

    async def read_blackboard(
        self,
        *,
        ids: list[str],
        tenant_id: str,
    ) -> ContextUnitPayload:
        """Read Blackboard records by UUID — strictly batched.

        Returns:
            Service response payload: ``{records: [...]}``.
        """
        ...

    # SynapseMixin
    async def record_synapse(
        self,
        *,
        tenant_id: str | None = None,
        agent_id: str,
        action_type: str,
        action_data: JsonDict | None = None,
        action_data_ref: str | None = None,
        thought_trace_ref: str | None = None,
        content_hash: str | None = None,
        graph_name: str | None = None,
        graph_run_id: str | None = None,
        node_id: str | None = None,
        node_name: str | None = None,
        node_role: str = "worker",
        scope_path: str | None = None,
        context_summary: str | None = None,
        client_id: str | None = None,
        fault_class: str | None = None,
        status: str = "active",
        q_action: float = 0.5,
        q_hypothesis: float = 0.5,
        q_relevance: float = 0.5,
        metadata: JsonDict | None = None,
    ) -> ContextUnitPayload:
        """Record one BrainSynapse learning trace.

        Returns:
            The service response payload unchanged (id, Q-values, status, etc.).
        """
        ...

    async def query_synapses(
        self,
        *,
        tenant_id: str | None = None,
        action_type: str | None = None,
        agent_id: str | None = None,
        node_role: str | None = None,
        status: str | None = None,
        scope_path: str | None = None,
        min_q: float = 0.6,
        limit: int = 5,
    ) -> list[SynapseRecord]:
        """Query BrainSynapses, ranked by q_composite and bounded by limit.

        Returns:
            Rows ordered by q_composite descending.
        """
        ...

    async def update_synapse_q(
        self,
        *,
        synapse_id: str,
        q_action: float | None = None,
        q_hypothesis: float | None = None,
        q_relevance: float | None = None,
        fault_class: str | None = None,
        status: str | None = None,
        metadata: JsonDict | None = None,
        review_id: str | None = None,
        event_id: str | None = None,
        reward_source: str | None = None,
        node_role: str | None = None,
        success: bool | None = None,
        current_q_action: float | None = None,
        current_q_hypothesis: float | None = None,
        current_q_relevance: float | None = None,
    ) -> ContextUnitPayload:
        """Update Q-values/fault/status on one tenant-owned Synapse.

        Returns:
            The service response payload unchanged (id, Q-values, updated_at).
        """
        ...


@runtime_checkable
class BrainKnowledgeGraphClient(Protocol):
    """Optional Brain client capability for knowledge-graph queries."""

    async def query_kg(
        self,
        *,
        tenant_id: str,
        entity: str,
        direction: str,
        depth: int,
    ) -> object:
        """Query the knowledge graph."""
        ...


def get_brain_client(tenant_id: str, access_token: ContextToken) -> BrainClientProtocol:
    """Construct a BrainClient scoped to a specific tenant and caller token."""
    from contextunity.core.sdk import BrainClient

    return BrainClient(
        tenant_id=tenant_id,
        token=access_token,
    )


_get_brain_client = get_brain_client
