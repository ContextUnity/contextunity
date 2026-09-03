"""Typed public-SDK doubles for Brain-read control executor tests."""

from __future__ import annotations

import asyncio
from uuid import UUID

from contextunity.core.sdk.conversation import ConversationProjection, ConversationRecord
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.search_cells import (
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCase, FaultOccurrence

from contextunity.router.cortex.brain_reads.coalescer import ExactBrainReadCoalescer

from .test_brain_executors import BrainSdkBoundaryDouble


class FinalWaiterCleanupBarrier:
    """Typed test barrier for the completed-owner cleanup lifecycle."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def pause(self) -> None:
        """Pause final waiter cleanup until the test releases it."""
        self.entered.set()
        await self.release.wait()


def create_brain_read_coalescer_for_test(
    *,
    barrier: FinalWaiterCleanupBarrier,
) -> ExactBrainReadCoalescer:
    """Build a coalescer with the private final-cleanup test barrier."""
    return ExactBrainReadCoalescer.from_test_factory(
        enabled=True,
        max_inflight=100,
        per_tenant_max_inflight=50,
        final_waiter_cleanup_barrier=barrier,
    )


class ControlledBrainReadClient(BrainSdkBoundaryDouble):
    """Public Brain SDK double that records bounded read limits."""

    def __init__(self) -> None:
        super().__init__()
        self.search_limits: list[int] = []
        self.fact_limits: list[int] = []
        self.history_limits: list[int] = []
        self.synapse_limits: list[int] = []
        self.gate_off = False
        self.cell_error: ConnectionError | None = None
        self.occurrences: list[FaultOccurrence] = []
        self.constructor_tenants: list[str] = []

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        """Persist the public UDB fault RPC request in the boundary double."""
        self.occurrences.append(occurrence)
        return DebugCase(
            case_id=occurrence.occurrence_id,
            tenant_id=occurrence.tenant_id,
            fingerprint_version=occurrence.fingerprint_version,
            fingerprint=occurrence.fingerprint,
            fault_class=occurrence.fault_class,
            operation_kind=occurrence.operation_kind,
            policy_version=occurrence.policy_version,
            comparison_key=occurrence.comparison_key,
            state="open",
            fault_count=1,
            success_count=0,
            q_error=2 / 3,
            case_revision=1,
            first_occurred_at=occurrence.occurred_at,
            last_occurred_at=occurrence.occurred_at,
        )

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
    ) -> SearchCellsResult:
        del tenant_id, query_text, source_types, metadata_filter
        self.search_limits.append(limit)
        if self.search_error is not None:
            raise self.search_error
        summary = (
            SearchCellsSummary(decision="gate_off")
            if self.gate_off
            else SearchCellsSummary(decision="applied", effective_scope=scope)
        )
        return SearchCellsResult(
            cells=(),
            summary=summary,
        )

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
        del tenant_id, query_text, cell_kind, source_type, scope_path, metadata_filter, user_id
        self.fact_limits.append(limit)
        if self.cell_error is not None:
            raise self.cell_error
        return []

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
        del tenant_id, projection, user_id, session_id, graph_run_id, older_than_days, offset
        self.history_limits.append(limit)
        return []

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
        del tenant_id, action_type, agent_id, node_role, status, scope_path, min_q
        self.synapse_limits.append(limit)
        return []


class CancellableBrainReadClient(ControlledBrainReadClient):
    """Public Brain SDK double whose search releases only on test control."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
    ) -> SearchCellsResult:
        del tenant_id, query_text, source_types, metadata_filter
        self.search_limits.append(limit)
        self.entered.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        return SearchCellsResult(
            cells=(),
            summary=SearchCellsSummary(decision="applied", effective_scope=scope),
        )
