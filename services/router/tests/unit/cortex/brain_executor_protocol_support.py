"""Complete public Brain SDK behavior not exercised by executor assertions."""

from __future__ import annotations

from collections.abc import AsyncIterator

from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engram_view import EngramViewIndex, EngramViewRequest
from contextunity.core.engrams import EngramQuery, EngramRecord
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCase, DebugCaseQuery, FaultOccurrence, RecoveryEvidence


async def _empty_engrams() -> AsyncIterator[EngramRecord]:
    records: tuple[EngramRecord, ...] = ()
    for record in records:
        yield record


class BrainSdkProtocolDefaults:
    """Fail-closed or empty behavior for unused public SDK protocol methods."""

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        del engram_id, scope
        return None

    async def get_engram_view(self, request: EngramViewRequest) -> EngramViewIndex | None:
        del request
        return None

    def query_engrams(self, query: EngramQuery | None = None) -> AsyncIterator[EngramRecord]:
        """Return an empty public Engram page unless a test overrides it."""
        del query
        return _empty_engrams()

    async def resolve_engrams_by_evidence_refs(
        self, request: ResolveEngramsByEvidenceRefsRequest
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Resolve no Engrams unless a test supplies an explicit reverse index."""
        del request
        return ResolveEngramsByEvidenceRefsResult()

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        del occurrence
        raise ConnectionError("UDB delivery is unavailable at the SDK boundary")

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        del evidence
        raise ConnectionError("UDB delivery is unavailable at the SDK boundary")

    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]:
        del query
        return []

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]:
        del query
        return []

    async def get_cell(
        self, *, cell_id: str, tenant_id: str | None = None, user_id: str | None = None
    ) -> ContextUnitPayload | None:
        del cell_id, tenant_id, user_id
        return None

    async def enqueue_cell_embedding(
        self, *, tenant_id: str, cell_id: str, content_hash: str
    ) -> ContextUnitPayload:
        return {
            "accepted": True,
            "cell_id": cell_id,
            "content_hash": content_hash,
            "tenant_id": tenant_id,
        }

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
        del content, metadata, ttl_seconds, created_by
        return {"scope_path": scope_path, "tenant_id": tenant_id}

    async def read_blackboard(self, *, ids: list[str], tenant_id: str) -> ContextUnitPayload:
        return {"records": ids, "tenant_id": tenant_id}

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
        del (
            tenant_id,
            agent_id,
            action_type,
            action_data,
            action_data_ref,
            thought_trace_ref,
            content_hash,
            graph_name,
            graph_run_id,
            node_id,
            node_name,
            node_role,
            scope_path,
            context_summary,
            client_id,
            fault_class,
            status,
            q_action,
            q_hypothesis,
            q_relevance,
            metadata,
        )
        return {"id": "synapse-001"}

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
        del tenant_id, action_type, agent_id, node_role, status, scope_path, min_q, limit
        return []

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
        del (
            q_action,
            q_hypothesis,
            q_relevance,
            fault_class,
            status,
            metadata,
            review_id,
            event_id,
            reward_source,
            node_role,
            success,
            current_q_action,
            current_q_hypothesis,
            current_q_relevance,
        )
        return {"id": synapse_id}
