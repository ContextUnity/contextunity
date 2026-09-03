"""Runtime tests for Phase 3 Memory Synthesis Workflow foundation."""

from __future__ import annotations

import asyncio

import pytest
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis import (
    MemorySynthesisRequest,
    dedupe_candidates,
    extract_candidate_cells,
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
async def test_existing_durable_embedding_job_is_idempotent_success() -> None:
    brain = FakeBrain(
        [conversation_record("record-1")],
        enqueue_accepted=False,
        enqueue_status="ready",
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.embedding_enqueued == 0
    assert result.embedding_existing == result.accepted_cells > 0
    assert result.embedding_failed == 0
    assert brain.cleanup_conversation_record_ids


@pytest.mark.asyncio
async def test_embedding_enqueue_concurrency_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = asyncio.Event()

    class _ConcurrentBrain(FakeBrain):
        active = 0
        peak = 0

        async def enqueue_cell_embedding(
            self, *, tenant_id: str, cell_id: str, content_hash: str
        ) -> ContextUnitPayload:
            self.active += 1
            self.peak = max(self.peak, self.active)
            if self.peak >= 2:
                release.set()
            try:
                await asyncio.wait_for(release.wait(), timeout=1.0)
                return await super().enqueue_cell_embedding(
                    tenant_id=tenant_id,
                    cell_id=cell_id,
                    content_hash=content_hash,
                )
            finally:
                self.active -= 1

    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENQUEUE_CONCURRENCY", "2")
    reset_config()
    brain = _ConcurrentBrain(
        [
            conversation_record(
                "record-1",
                metadata={
                    "synthesis_candidates": [
                        {
                            "fact_key": f"fact-{index}",
                            "content": f"stable preference {index}",
                            "confidence": 0.8,
                        }
                        for index in range(6)
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert brain.peak == 2
    assert result.embedding_enqueued == result.accepted_cells


@pytest.mark.asyncio
async def test_memory_synthesis_empty_conversation_record_batch_completes_without_writes() -> None:
    brain = FakeBrain([])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.conversation_records == 0
    assert result.accepted_cells == 0
    assert brain.upserts == []


def test_memory_synthesis_dedupes_duplicate_candidates() -> None:
    first = conversation_record(
        "record-1",
        metadata={"synthesis_candidates": [{"fact_key": "pref", "content": "Uses dark mode"}]},
    )
    second = conversation_record(
        "record-2",
        metadata={"synthesis_candidates": [{"fact_key": "pref", "content": "Uses dark mode"}]},
    )
    candidates = extract_candidate_cells(
        [first, second],
        tenant_id="acme",
    )
    deduped, duplicates = dedupe_candidates(candidates)

    assert duplicates >= 1
    pref = [c for c in deduped if c.fact_key == "pref"]
    assert len(pref) == 1
    assert sorted(pref[0].source_conversation_record_ids) == sorted([str(first.record_id), str(second.record_id)])


def test_memory_synthesis_skips_non_semantic_counter_signals() -> None:
    candidates = extract_candidate_cells([conversation_record("record-1")], tenant_id="acme")

    assert {candidate.fact_key for candidate in candidates} == {"first_interaction", "last_interaction"}
    assert all(candidate.confidence == 0.4 for candidate in candidates)


def test_memory_synthesis_dedupes_same_content_across_fact_keys() -> None:
    candidates = extract_candidate_cells(
        [
            conversation_record(
                "record-1",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "pref", "content": "Uses dark mode", "confidence": 0.6},
                        {"fact_key": "theme", "content": "Uses dark mode", "confidence": 0.9},
                    ]
                },
            )
        ],
        tenant_id="acme",
    )
    deduped, duplicates = dedupe_candidates(candidates)

    dark_mode = [c for c in deduped if c.content.strip().lower() == "uses dark mode"]
    assert len(dark_mode) == 1
    assert dark_mode[0].fact_key == "theme"
    assert dark_mode[0].confidence == 0.9
    assert duplicates >= 1
