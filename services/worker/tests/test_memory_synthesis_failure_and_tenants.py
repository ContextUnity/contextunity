"""Runtime tests for Phase 3 Memory Synthesis Workflow foundation."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.payload import get_str
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis import (
    MemorySynthesisRequest,
    run_memory_synthesis,
)
from pydantic import ValidationError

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
async def test_memory_synthesis_rejects_card_candidate_to_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            conversation_record(
                "record-card",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "payment", "content": "card 4111 1111 1111 1111 on file", "confidence": 0.7}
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
    assert result.dlq_events == 1
    assert get_str(dlq.events[0], "event_type") == "policy_rejection"
    assert "4111" not in str(dlq.events[0])
    assert brain.cleanup_conversation_record_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_brain_unavailable_writes_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "failed"
    assert result.reason == "brain_unavailable"
    assert result.dlq_events == 1
    assert get_str(dlq.events[0], "event_type") == "synthesis_failed"
    assert brain.upserts == []
    assert brain.cleanup_conversation_record_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_synapse_q_failure_partial_failure_skips_retention() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([conversation_record("record-1", metadata={"synapse_ids": ["syn-1"]})], fail_q=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "partial_failure"
    assert result.reason == "update_synapse_q_failed"
    assert result.accepted_cells >= 1
    assert result.dlq_events == 1
    assert brain.upserts
    assert brain.q_updates == []
    assert brain.cleanup_conversation_record_ids == []
    assert brain.prune_calls == 0
    assert get_str(dlq.events[0], "error_code") == "memory_synthesis.update_synapse_q_failed"


@pytest.mark.asyncio
async def test_memory_synthesis_null_request_round_robins_worker_tenants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_TENANTS", "acme,beta,gamma")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "scheduled")
    reset_config()
    brain = FakeBrain([])

    tenants: list[str] = []
    for _ in range(4):
        result = await run_memory_synthesis(None, brain=brain, dlq_writer=FakeDlq())
        assert result.status == "completed"
        tenants.append(result.tenant_id)

    assert tenants == ["acme", "beta", "gamma", "acme"]
    assert brain.get_calls == ["acme", "beta", "gamma", "acme"]


@pytest.mark.asyncio
async def test_memory_synthesis_null_request_rejects_empty_worker_tenants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_TENANTS", "")
    reset_config()

    with pytest.raises(ValidationError, match="WORKER_TENANTS is required"):
        await run_memory_synthesis(None, brain=FakeBrain([]), dlq_writer=FakeDlq())
