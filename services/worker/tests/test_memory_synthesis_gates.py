"""Runtime tests for Phase 3 Memory Synthesis Workflow foundation."""

from __future__ import annotations

import pytest
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis import (
    MemorySynthesisRequest,
    run_memory_synthesis,
)
from memory_synthesis_helpers import (
    FakeBrain,
    FakeDlq,
    configure_memory_synthesis_env,
    conversation_record,
    grpc_conversation_record,
    reset_memory_synthesis_env,
)


@pytest.fixture(autouse=True)
def _memory_synthesis_config(monkeypatch: pytest.MonkeyPatch):
    configure_memory_synthesis_env(monkeypatch)
    yield
    reset_memory_synthesis_env()


@pytest.mark.asyncio
async def test_memory_synthesis_gate_off_skips_without_calling_brain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENABLED", "false")
    reset_config()
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "skipped"
    assert result.reason == "disabled"
    assert brain.upserts == []


@pytest.mark.asyncio
async def test_threshold_mode_skips_below_backlog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "threshold")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_THRESHOLD_CONVERSATION_RECORDS", "10")
    reset_config()
    brain = FakeBrain([conversation_record("record-1")], conversation_record_total=9)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", trigger_mode="threshold"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "skipped"
    assert result.reason == "threshold_not_reached"
    assert brain.get_calls == []


@pytest.mark.asyncio
async def test_threshold_mode_runs_at_backlog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "threshold")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_THRESHOLD_CONVERSATION_RECORDS", "10")
    reset_config()
    brain = FakeBrain([conversation_record("record-1")], conversation_record_total=10)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", trigger_mode="threshold"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert brain.get_calls == ["acme"]


@pytest.mark.asyncio
async def test_memory_synthesis_writes_cells_updates_q_and_prunes() -> None:
    first = conversation_record("record-1", metadata={"synapse_ids": ["syn-1"]})
    second = conversation_record("record-2", metadata={"synapse_ids": ["syn-1"]}, source_hash="sha256:" + "c" * 64)
    brain = FakeBrain([first, second])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", prune_blackboard=True),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.accepted_cells == len(brain.upserts)
    assert result.embedding_enqueued == len(brain.upserts)
    assert result.embedding_existing == 0
    assert result.embedding_failed == 0
    assert brain.capability_calls == ["acme"]
    assert brain.upserts
    assert len(brain.embedding_enqueues) == len(brain.upserts)
    assert all(row["tenant_id"] == "acme" for row in brain.embedding_enqueues)
    assert all(row["source_type"] == "synthesis" for row in brain.upserts)
    assert brain.q_updates
    assert len(brain.q_updates) == 1
    assert brain.q_updates[0]["metadata"]["content_hashes"]
    assert set(brain.cleanup_conversation_record_ids) == {
        str(first.record_id),
        str(second.record_id),
    }
    assert result.pruned_blackboard == 2
    assert any(row["metadata"]["source_hashes"] for row in brain.upserts)
    assert any(row["metadata"]["graph_run_ids"] for row in brain.upserts)


@pytest.mark.asyncio
async def test_memory_synthesis_preserves_provenance_from_grpc_conversation_record_metadata() -> None:
    record = grpc_conversation_record(
        "record-1",
        metadata={"synapse_ids": ["syn-1"]},
    )
    brain = FakeBrain([record])

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=FakeDlq())

    assert result.status == "completed"
    assert brain.q_updates
    assert any(record.source_hash in row["metadata"]["source_hashes"] for row in brain.upserts)
    assert any(str(record.graph_run_id) in row["metadata"]["graph_run_ids"] for row in brain.upserts)
