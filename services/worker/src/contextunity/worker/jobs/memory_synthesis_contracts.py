"""Contracts for the Phase 3 Memory Synthesis workflow."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from contextunity.core.sdk.conversation import (
    ConversationHistoryStats,
    ConversationRecord,
    ConversationRetentionReceipt,
)
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.search_cells import CellKind, CellVisibility
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCase, FaultOccurrence
from pydantic import BaseModel, ConfigDict, Field

SynthesisStatus = Literal["skipped", "completed", "partial_failure", "failed", "rejected"]
TriggerMode = Literal["scheduled", "threshold", "admin"]
SynthesisStepStatus = Literal["succeeded", "failed"]
SynthesisTraceOutcome = Literal["created", "duplicate", "unavailable"]
SynthesisConversationRecord = ConversationRecord


class BrainSynthesisClient(Protocol):
    """Brain SDK methods used by the synthesis activity."""

    async def query_conversation_history(
        self,
        *,
        tenant_id: str,
        projection: Literal["older_than"],
        older_than_days: int,
        limit: int,
    ) -> Sequence[SynthesisConversationRecord]: ...

    async def get_conversation_history_stats(self, *, tenant_id: str) -> ConversationHistoryStats: ...

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload: ...

    async def upsert_cell(
        self,
        *,
        cell_kind: CellKind,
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
        visibility: CellVisibility = "tenant",
    ) -> ContextUnitPayload: ...

    async def enqueue_cell_embedding(
        self, *, tenant_id: str, cell_id: str, content_hash: str
    ) -> ContextUnitPayload: ...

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
    ) -> ContextUnitPayload: ...

    async def apply_conversation_retention(
        self,
        *,
        tenant_id: str,
        record_ids: list[UUID],
        cutoff: datetime,
        hold_evidence_hash: str,
    ) -> ConversationRetentionReceipt: ...

    async def prune_expired_blackboard(self, *, tenant_id: str) -> int: ...

    async def finalize_execution_trace(self, *, terminal_trace: TerminalTraceWire) -> TraceFinalizationReceipt: ...

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase: ...


class MemorySynthesisRequest(BaseModel):
    """Runtime request for one bounded Memory Synthesis batch."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1)
    trigger_mode: TriggerMode = "admin"
    older_than_days: int = Field(default=30, ge=1, le=3650)
    batch_size: int = Field(default=100, ge=1, le=1000)
    dry_run: bool = False
    prune_blackboard: bool = True


class MemorySynthesisCandidate(BaseModel):
    """Candidate BrainCell produced from old conversation_records before policy filtering."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str
    user_id: str
    fact_key: str
    content: str
    confidence: float = Field(default=0.55, ge=0.0, le=1.0)
    source_conversation_record_ids: list[str] = Field(default_factory=list)
    source_hashes: list[str] = Field(default_factory=list)
    source_synapse_ids: list[str] = Field(default_factory=list)
    graph_run_ids: list[str] = Field(default_factory=list)
    content_hash: str


class MemorySynthesisRunRef(BaseModel):
    """Immutable tenant/run/trace correlation for one synthesis invocation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    run_id: UUID
    trace_id: UUID


class MemorySynthesisStepRef(BaseModel):
    """Raw-content-free reference to one bounded synthesis lifecycle step."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step_id: UUID
    sequence: int = Field(ge=0, le=15)
    name: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z][a-z0-9-]*(?:[.][a-z0-9-]+)*$",
    )
    status: SynthesisStepStatus
    error_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[a-z][a-z0-9_-]*(?:[.][a-z0-9_-]+)*$",
    )


class MemorySynthesisEvidenceRefs(BaseModel):
    """Bounded terminal evidence returned identically by PATH L and PATH T."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run: MemorySynthesisRunRef
    steps: list[MemorySynthesisStepRef] = Field(max_length=16)
    trace_outcome: SynthesisTraceOutcome
    fault_occurrence_id: UUID | None = None


class MemorySynthesisResult(BaseModel):
    """Result summary for one Memory Synthesis run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: SynthesisStatus
    tenant_id: str
    run_id: str
    reason: str | None = None
    conversation_records: int = 0
    candidates: int = 0
    accepted_cells: int = 0
    rejected_candidates: int = 0
    duplicate_candidates: int = 0
    embedding_enqueued: int = 0
    embedding_existing: int = 0
    embedding_failed: int = 0
    q_updates: int = 0
    deleted_conversation_records: int = 0
    pruned_blackboard: int = 0
    dlq_events: int = 0
    dry_run: bool = False
    evidence: MemorySynthesisEvidenceRefs | None = None


__all__ = [
    "BrainSynthesisClient",
    "MemorySynthesisEvidenceRefs",
    "MemorySynthesisRunRef",
    "MemorySynthesisCandidate",
    "MemorySynthesisRequest",
    "MemorySynthesisResult",
    "MemorySynthesisStepRef",
    "SynthesisConversationRecord",
    "SynthesisStatus",
    "SynthesisStepStatus",
    "SynthesisTraceOutcome",
    "TriggerMode",
]
