"""Shared fakes for Memory Synthesis tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.sdk.conversation import (
    ConversationHistoryStats,
    ConversationRecord,
    ConversationRetentionReceipt,
    conversation_content_hash,
)
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.search_cells import CellVisibility
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCase, FaultOccurrence
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis_runtime import reset_tenant_round_robin


class FakeDlq:
    """In-memory DLQ-0 writer for synthesis tests."""

    def __init__(self) -> None:
        self.events: list[JsonDict] = []

    async def write(self, event: JsonDict) -> None:
        self.events.append(event)

    def replay(self) -> AsyncIterator[JsonDict]:
        async def _replay() -> AsyncIterator[JsonDict]:
            for event in self.events:
                yield event

        return _replay()


class FakeBrain:
    """High-fidelity fake for the Brain SDK methods used by synthesis."""

    def __init__(
        self,
        conversation_records: list[ConversationRecord],
        *,
        fail_upsert: bool = False,
        fail_get: bool = False,
        fail_q: bool = False,
        fail_cleanup: bool = False,
        fail_prune: bool = False,
        conversation_record_total: int | None = None,
        fail_stats: bool = False,
        fail_enqueue: bool = False,
        embedding_capability_status: str = "ready",
        enqueue_accepted: bool = True,
        enqueue_status: str = "pending",
    ) -> None:
        self.conversation_records = conversation_records
        self.fail_upsert = fail_upsert
        self.fail_get = fail_get
        self.fail_q = fail_q
        self.fail_cleanup = fail_cleanup
        self.fail_prune = fail_prune
        self.conversation_record_total = (
            len(conversation_records) if conversation_record_total is None else conversation_record_total
        )
        self.fail_stats = fail_stats
        self.fail_enqueue = fail_enqueue
        self.embedding_capability_status = embedding_capability_status
        self.enqueue_accepted = enqueue_accepted
        self.enqueue_status = enqueue_status
        self.upserts: list[ContextUnitPayload] = []
        self.embedding_enqueues: list[ContextUnitPayload] = []
        self.q_updates: list[ContextUnitPayload] = []
        self.cleanup_conversation_record_ids: list[str] = []
        self.prune_calls = 0
        self.get_calls: list[str] = []
        self.capability_calls: list[str] = []

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload:
        self.capability_calls.append(tenant_id)
        if self.embedding_capability_status == "error":
            raise ConnectionError("embedding capability unavailable")
        return {
            "status": self.embedding_capability_status,
            "enabled": self.embedding_capability_status == "ready",
            "vector_backend_available": self.embedding_capability_status == "ready",
            "profile": "test-768",
            "dimension": 768,
        }

    async def get_conversation_history_stats(self, *, tenant_id: str = "default") -> ConversationHistoryStats:
        if self.fail_stats:
            raise ConnectionError("conversation_record stats unavailable")
        return ConversationHistoryStats(tenant_id=tenant_id, total=self.conversation_record_total)

    async def query_conversation_history(
        self,
        *,
        tenant_id: str,
        projection: str,
        older_than_days: int,
        limit: int,
    ) -> list[ConversationRecord]:
        self.get_calls.append(tenant_id)
        if self.fail_get:
            raise ConnectionError("brain unavailable")
        return self.conversation_records[:limit]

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
        visibility: CellVisibility = "tenant",
    ) -> ContextUnitPayload:
        if self.fail_upsert:
            raise ConnectionError("upsert failed")
        payload: ContextUnitPayload = {
            "cell_kind": cell_kind,
            "content": content,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "metadata": metadata or {},
            "scope_path": scope_path,
            "content_hash": content_hash,
            "source_type": source_type,
            "source_ref": source_ref,
            "confidence": confidence,
            "visibility": visibility,
        }
        self.upserts.append(payload)
        return {"id": f"cell-{len(self.upserts)}", "content_hash": content_hash}

    async def enqueue_cell_embedding(self, *, tenant_id: str, cell_id: str, content_hash: str) -> ContextUnitPayload:
        payload: ContextUnitPayload = {
            "tenant_id": tenant_id,
            "cell_id": cell_id,
            "content_hash": content_hash,
        }
        self.embedding_enqueues.append(payload)
        if self.fail_enqueue:
            return {"accepted": False, "status": "rejected", "reason_code": "embedding_disabled"}
        return {
            "accepted": self.enqueue_accepted,
            "status": self.enqueue_status,
            "job_id": f"job-{cell_id}",
        }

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
    ) -> ContextUnitPayload:
        if self.fail_q:
            raise ConnectionError("synapse q update failed")
        payload: ContextUnitPayload = {
            "synapse_id": synapse_id,
            "q_action": q_action,
            "q_hypothesis": q_hypothesis,
            "q_relevance": q_relevance,
            "status": status,
            "metadata": metadata or {},
            "event_id": event_id,
        }
        self.q_updates.append(payload)
        return payload

    async def apply_conversation_retention(
        self,
        *,
        tenant_id: str = "default",
        record_ids: list[UUID],
        cutoff: datetime,
        hold_evidence_hash: str,
    ) -> ConversationRetentionReceipt:
        if self.fail_cleanup:
            raise ConnectionError("retention cleanup failed")
        self.cleanup_conversation_record_ids = [str(record_id) for record_id in record_ids]
        return ConversationRetentionReceipt(
            tenant_id=tenant_id,
            deleted_count=len(record_ids),
            policy_version="contextunity.conversation-retention/v1",
            hold_evidence_hash=hold_evidence_hash,
        )

    async def prune_expired_blackboard(self, *, tenant_id: str) -> int:
        if self.fail_prune:
            raise ConnectionError("prune failed")
        self.prune_calls += 1
        return 2

    async def finalize_execution_trace(self, *, terminal_trace: TerminalTraceWire) -> TraceFinalizationReceipt:
        _ = terminal_trace
        raise AssertionError("unexpected synthesis Trace write while observer is disabled")

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        _ = occurrence
        raise AssertionError("unexpected synthesis UDB write while observer is disabled")


def configure_memory_synthesis_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tenants: str = "acme,beta",
    enabled: str = "true",
    trigger_mode: str = "admin",
) -> None:
    reset_config()
    reset_core_config()
    reset_tenant_round_robin()
    monkeypatch.setenv("WORKER_TENANTS", tenants)
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENABLED", enabled)
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", trigger_mode)
    monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "true")


@pytest.fixture(autouse=True)
def memory_synthesis_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Reset the shared synthesis configuration around each component test."""
    configure_memory_synthesis_env(monkeypatch)
    yield
    reset_memory_synthesis_env()


def reset_memory_synthesis_env() -> None:
    reset_config()
    reset_core_config()
    reset_tenant_round_robin()


def conversation_record(
    conversation_record_id: str,
    *,
    user_id: str = "user-1",
    metadata: JsonDict | None = None,
    source_hash: str = "sha256:test",
) -> ConversationRecord:
    content = "old conversation record"
    return ConversationRecord(
        record_id=uuid5(NAMESPACE_URL, f"test:conversation:{conversation_record_id}"),
        tenant_id="acme",
        user_id=user_id,
        session_id="session-test",
        role="assistant",
        kind="turn_summary",
        content=content,
        content_hash=conversation_content_hash(content),
        source_hash=(
            source_hash if source_hash.startswith("sha256:") and len(source_hash) == 71 else "sha256:" + "b" * 64
        ),
        graph_run_id=uuid5(NAMESPACE_URL, f"test:run:{conversation_record_id}"),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        metadata_version=1,
        idempotency_key=f"test:{conversation_record_id}",
        metadata=metadata or {},
    )


def grpc_conversation_record(conversation_record_id: str, *, metadata: JsonDict) -> ConversationRecord:
    return conversation_record(conversation_record_id, metadata=metadata)
