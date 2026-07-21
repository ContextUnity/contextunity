"""Bounded BrainCell persistence and embedding enqueue for synthesis."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from contextunity.core.braincell_identity import exact_content_fingerprint
from contextunity.core.dlq import DlqWriter
from contextunity.core.faults import UPSTREAM_FAULT
from contextunity.core.narrowing import str_list_as_json
from contextunity.core.sdk.payload import get_str

from .memory_synthesis_contracts import BrainSynthesisClient, MemorySynthesisCandidate
from .memory_synthesis_support import write_synthesis_dlq

_DURABLE_EMBEDDING_STATUSES = frozenset({"pending", "processing", "ready"})


@dataclass(frozen=True)
class SynthesisPersistenceOutcome:
    """Exact bounded persistence counts and successfully durable candidates."""

    upserted: list[MemorySynthesisCandidate]
    durable: list[MemorySynthesisCandidate]
    embedding_enqueued: int
    embedding_existing: int
    embedding_failed: int
    dlq_events: int
    failure_reason: str | None


@dataclass(frozen=True)
class _CandidateOutcome:
    candidate: MemorySynthesisCandidate
    upserted: bool
    enqueue_status: str | None = None
    newly_enqueued: bool = False
    error_code: str | None = None
    error: BaseException | None = None


async def _persist_one(
    *,
    client: BrainSynthesisClient,
    candidate: MemorySynthesisCandidate,
    tenant_id: str,
    run_id: str,
    semaphore: asyncio.Semaphore,
) -> _CandidateOutcome:
    async with semaphore:
        try:
            stored = await client.upsert_cell(
                tenant_id=tenant_id,
                user_id=candidate.user_id,
                cell_kind="fact",
                content=candidate.content,
                metadata={
                    "phase": 3,
                    "source": "memory_synthesis",
                    "fact_key": candidate.fact_key,
                    "synthesis_run_id": run_id,
                    "source_conversation_record_ids": str_list_as_json(candidate.source_conversation_record_ids),
                    "source_hashes": str_list_as_json(candidate.source_hashes),
                    "graph_run_ids": str_list_as_json(candidate.graph_run_ids),
                    "content_fingerprint": exact_content_fingerprint(
                        tenant_id=tenant_id,
                        user_id=candidate.user_id,
                        cell_kind="fact",
                        content=candidate.content,
                    ),
                },
                scope_path=f"{tenant_id}.memory_synthesis.{candidate.user_id}",
                content_hash=candidate.content_hash,
                source_type="synthesis",
                source_ref=",".join(candidate.source_conversation_record_ids),
                confidence=candidate.confidence,
            )
        except Exception as exc:
            return _CandidateOutcome(
                candidate=candidate,
                upserted=False,
                error_code="memory_synthesis.upsert_cell_failed",
                error=exc,
            )
        try:
            cell_id = get_str(stored, "id")
            if not cell_id:
                raise RuntimeError("Brain UpsertCell response omitted cell id")
            enqueue_result = await client.enqueue_cell_embedding(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=candidate.content_hash,
            )
            status = get_str(enqueue_result, "status")
            if status not in _DURABLE_EMBEDDING_STATUSES:
                raise RuntimeError("Brain rejected the embedding enqueue request")
            return _CandidateOutcome(
                candidate=candidate,
                upserted=True,
                enqueue_status=status,
                newly_enqueued=enqueue_result.get("accepted") is True,
            )
        except Exception as exc:
            return _CandidateOutcome(
                candidate=candidate,
                upserted=True,
                error_code="memory_synthesis.embedding_enqueue_failed",
                error=exc,
            )


async def persist_synthesis_candidates(
    *,
    client: BrainSynthesisClient,
    writer: DlqWriter,
    candidates: list[MemorySynthesisCandidate],
    tenant_id: str,
    run_id: str,
    concurrency: int,
) -> SynthesisPersistenceOutcome:
    """Upsert and enqueue every candidate with one bounded concurrency limit."""
    semaphore = asyncio.Semaphore(concurrency)
    outcomes = await asyncio.gather(
        *(
            _persist_one(
                client=client,
                candidate=candidate,
                tenant_id=tenant_id,
                run_id=run_id,
                semaphore=semaphore,
            )
            for candidate in candidates
        )
    )
    dlq_events = 0
    for outcome in outcomes:
        if outcome.error_code is None:
            continue
        await write_synthesis_dlq(
            writer,
            exc=outcome.error or RuntimeError(outcome.error_code),
            event_type="synthesis_failed",
            error_code=outcome.error_code,
            tenant_id=tenant_id,
            run_id=run_id,
            retryable=True,
            fault_class=UPSTREAM_FAULT,
            content_hash=outcome.candidate.content_hash,
            metadata={
                "fact_key": outcome.candidate.fact_key,
                "source_conversation_record_ids": str_list_as_json(outcome.candidate.source_conversation_record_ids),
            },
        )
        dlq_events += 1
    upserted = [item.candidate for item in outcomes if item.upserted]
    durable = [item.candidate for item in outcomes if item.enqueue_status in _DURABLE_EMBEDDING_STATUSES]
    upsert_failed = any(not item.upserted for item in outcomes)
    embedding_failed = sum(
        item.upserted and item.enqueue_status not in _DURABLE_EMBEDDING_STATUSES for item in outcomes
    )
    return SynthesisPersistenceOutcome(
        upserted=upserted,
        durable=durable,
        embedding_enqueued=sum(item.newly_enqueued for item in outcomes),
        embedding_existing=sum(
            item.enqueue_status in _DURABLE_EMBEDDING_STATUSES and not item.newly_enqueued for item in outcomes
        ),
        embedding_failed=embedding_failed,
        dlq_events=dlq_events,
        failure_reason=(
            "upsert_cell_failed" if upsert_failed else "embedding_enqueue_failed" if embedding_failed else None
        ),
    )


__all__ = ["SynthesisPersistenceOutcome", "persist_synthesis_candidates"]
