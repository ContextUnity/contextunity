"""Runtime tests for Phase 3 Memory Synthesis Workflow foundation."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.payload import get_str
from contextunity.worker.jobs.memory_synthesis import (
    MemorySynthesisRequest,
    run_memory_synthesis,
)

from .memory_synthesis_helpers import (
    FakeBrain,
    FakeDlq,
    conversation_record,
)
from .memory_synthesis_helpers import (
    memory_synthesis_config as _memory_synthesis_config,
)

_AUTOUSE_FIXTURES = (_memory_synthesis_config,)


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_pii_candidate_to_dlq_without_deleting_conversation_record() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            conversation_record(
                "record-pii",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "contact", "content": "email patient@example.com", "confidence": 0.7}
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "completed"
    assert result.rejected_candidates == 1
    assert result.dlq_events == 1
    assert get_str(dlq.events[0], "event_type") == "policy_rejection"
    assert "patient@example.com" not in str(dlq.events[0])
    assert brain.cleanup_conversation_record_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_iban_candidate_to_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            conversation_record(
                "record-iban",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "payment", "content": "IBAN GB82WEST12345698765432", "confidence": 0.7}
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.rejected_candidates == 1
    assert get_str(dlq.events[0], "event_type") == "policy_rejection"
    assert "GB82WEST12345698765432" not in str(dlq.events[0])


@pytest.mark.asyncio
async def test_memory_synthesis_upsert_failure_writes_dlq_and_skips_cleanup() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([conversation_record("record-1", metadata={"synapse_ids": ["syn-1"]})], fail_upsert=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "partial_failure"
    assert result.reason == "upsert_cell_failed"
    assert result.dlq_events == 1
    assert brain.cleanup_conversation_record_ids == []
    assert brain.q_updates == []
    assert brain.prune_calls == 0


@pytest.mark.asyncio
async def test_memory_synthesis_enqueue_failure_is_partial_and_skips_cleanup() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [conversation_record("record-1", metadata={"synapse_ids": ["syn-1"]})],
        fail_enqueue=True,
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "partial_failure"
    assert result.reason == "embedding_enqueue_failed"
    assert result.accepted_cells == len(brain.upserts) > 0
    assert result.embedding_failed == len(brain.upserts)
    assert brain.cleanup_conversation_record_ids == []
    assert brain.q_updates == []
    assert dlq.events
    assert all("old conversation_record" not in str(event) for event in dlq.events)


@pytest.mark.asyncio
async def test_embedding_preflight_rejects_before_conversation_record_read() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [conversation_record("record-1")],
        embedding_capability_status="unavailable",
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "rejected"
    assert result.reason == "embedding_unavailable"
    assert brain.capability_calls == ["acme"]
    assert brain.get_calls == []
    assert brain.upserts == []
    assert get_str(dlq.events[0], "error_code") == "memory_synthesis.embedding_unavailable"
