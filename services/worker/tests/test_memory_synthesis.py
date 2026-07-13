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
from memory_synthesis_helpers import (
    FakeBrain,
    FakeDlq,
    configure_memory_synthesis_env,
    episode,
    grpc_episode,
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
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_THRESHOLD_EPISODES", "10")
    reset_config()
    brain = FakeBrain([episode("ep-1")], episode_total=9)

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
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_THRESHOLD_EPISODES", "10")
    reset_config()
    brain = FakeBrain([episode("ep-1")], episode_total=10)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", trigger_mode="threshold"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert brain.get_calls == ["acme"]


@pytest.mark.asyncio
async def test_memory_synthesis_writes_cells_updates_q_and_prunes() -> None:
    brain = FakeBrain(
        [
            episode("ep-1", metadata={"synapse_ids": ["syn-1"]}),
            episode("ep-2", metadata={"synapse_ids": ["syn-1"]}, source_hash="sha256:other"),
        ]
    )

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
    assert set(brain.cleanup_episode_ids) == {"ep-1", "ep-2"}
    assert result.pruned_blackboard == 2
    assert any(row["metadata"]["source_hashes"] for row in brain.upserts)
    assert any(row["metadata"]["graph_run_ids"] for row in brain.upserts)


@pytest.mark.asyncio
async def test_memory_synthesis_preserves_provenance_from_grpc_episode_metadata() -> None:
    brain = FakeBrain(
        [
            grpc_episode(
                "ep-1",
                metadata={
                    "source_hash": "sha256:from-metadata",
                    "graph_run_id": "graph-run-1",
                    "synapse_ids": ["syn-1"],
                },
            )
        ]
    )

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=FakeDlq())

    assert result.status == "completed"
    assert brain.q_updates
    assert any("sha256:from-metadata" in row["metadata"]["source_hashes"] for row in brain.upserts)
    assert any("graph-run-1" in row["metadata"]["graph_run_ids"] for row in brain.upserts)


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_pii_candidate_to_dlq_without_deleting_episode() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            episode(
                "ep-pii",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "contact", "content": "email patient@example.com", "confidence": 0.7}
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.status == "completed"
    assert result.rejected_candidates == 1
    assert result.dlq_events == 1
    assert dlq.events[0]["event_type"] == "policy_rejection"
    assert "patient@example.com" not in str(dlq.events[0])
    assert brain.cleanup_episode_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_iban_candidate_to_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            episode(
                "ep-iban",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "payment", "content": "IBAN GB82WEST12345698765432", "confidence": 0.7}
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.rejected_candidates == 1
    assert dlq.events[0]["event_type"] == "policy_rejection"
    assert "GB82WEST12345698765432" not in str(dlq.events[0])


@pytest.mark.asyncio
async def test_memory_synthesis_upsert_failure_writes_dlq_and_skips_cleanup() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([episode("ep-1", metadata={"synapse_ids": ["syn-1"]})], fail_upsert=True)

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.status == "partial_failure"
    assert result.reason == "upsert_cell_failed"
    assert result.dlq_events == 1
    assert brain.cleanup_episode_ids == []
    assert brain.q_updates == []
    assert brain.prune_calls == 0


@pytest.mark.asyncio
async def test_memory_synthesis_enqueue_failure_is_partial_and_skips_cleanup() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [episode("ep-1", metadata={"synapse_ids": ["syn-1"]})],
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
    assert brain.cleanup_episode_ids == []
    assert brain.q_updates == []
    assert dlq.events
    assert all("old episode" not in str(event) for event in dlq.events)


@pytest.mark.asyncio
async def test_embedding_preflight_rejects_before_episode_read() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [episode("ep-1")],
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
    assert dlq.events[0]["error_code"] == "memory_synthesis.embedding_unavailable"


@pytest.mark.asyncio
async def test_existing_durable_embedding_job_is_idempotent_success() -> None:
    brain = FakeBrain(
        [episode("ep-1")],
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
    assert brain.cleanup_episode_ids


@pytest.mark.asyncio
async def test_embedding_enqueue_concurrency_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _ConcurrentBrain(FakeBrain):
        active = 0
        peak = 0

        async def enqueue_cell_embedding(
            self, *, tenant_id: str, cell_id: str, content_hash: str
        ) -> ContextUnitPayload:
            self.active += 1
            self.peak = max(self.peak, self.active)
            try:
                await asyncio.sleep(0.01)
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
            episode(
                "ep-1",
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
async def test_memory_synthesis_empty_episode_batch_completes_without_writes() -> None:
    brain = FakeBrain([])

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=FakeDlq())

    assert result.status == "completed"
    assert result.episodes == 0
    assert result.accepted_cells == 0
    assert brain.upserts == []


def test_memory_synthesis_dedupes_duplicate_candidates() -> None:
    candidates = extract_candidate_cells(
        [
            episode("ep-1", metadata={"synthesis_candidates": [{"fact_key": "pref", "content": "Uses dark mode"}]}),
            episode("ep-2", metadata={"synthesis_candidates": [{"fact_key": "pref", "content": "Uses dark mode"}]}),
        ],
        tenant_id="acme",
    )
    deduped, duplicates = dedupe_candidates(candidates)

    assert duplicates >= 1
    pref = [c for c in deduped if c.fact_key == "pref"]
    assert len(pref) == 1
    assert sorted(pref[0].source_episode_ids) == ["ep-1", "ep-2"]


def test_memory_synthesis_skips_non_semantic_counter_signals() -> None:
    candidates = extract_candidate_cells([episode("ep-1")], tenant_id="acme")

    assert {candidate.fact_key for candidate in candidates} == {"first_interaction", "last_interaction"}
    assert all(candidate.confidence == 0.4 for candidate in candidates)


def test_memory_synthesis_dedupes_same_content_across_fact_keys() -> None:
    candidates = extract_candidate_cells(
        [
            episode(
                "ep-1",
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


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_card_candidate_to_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain(
        [
            episode(
                "ep-card",
                metadata={
                    "synthesis_candidates": [
                        {"fact_key": "payment", "content": "card 4111 1111 1111 1111 on file", "confidence": 0.7}
                    ]
                },
            )
        ]
    )

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.rejected_candidates == 1
    assert result.dlq_events == 1
    assert dlq.events[0]["event_type"] == "policy_rejection"
    assert "4111" not in str(dlq.events[0])
    assert brain.cleanup_episode_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_brain_unavailable_writes_dlq() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.status == "failed"
    assert result.reason == "brain_unavailable"
    assert result.dlq_events == 1
    assert dlq.events[0]["event_type"] == "synthesis_failed"
    assert brain.upserts == []
    assert brain.cleanup_episode_ids == []


@pytest.mark.asyncio
async def test_memory_synthesis_synapse_q_failure_partial_failure_skips_retention() -> None:
    dlq = FakeDlq()
    brain = FakeBrain([episode("ep-1", metadata={"synapse_ids": ["syn-1"]})], fail_q=True)

    result = await run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), brain=brain, dlq_writer=dlq)

    assert result.status == "partial_failure"
    assert result.reason == "update_synapse_q_failed"
    assert result.accepted_cells >= 1
    assert result.dlq_events == 1
    assert brain.upserts
    assert brain.q_updates == []
    assert brain.cleanup_episode_ids == []
    assert brain.prune_calls == 0
    assert dlq.events[0]["error_code"] == "memory_synthesis.update_synapse_q_failed"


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
