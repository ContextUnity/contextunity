"""Runtime implementation for Memory Synthesis."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from contextunity.core.dlq import DlqWriter, LocalFileDlqWriter
from contextunity.core.faults import POLICY_FAULT, UPSTREAM_FAULT
from contextunity.core.narrowing import str_list_as_json
from contextunity.core.sdk.conversation import conversation_retention_evidence_hash
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.core.brain_token import create_brain_client, resolve_brain_project_id
from contextunity.worker.core.tenant_gate import is_reserved_worker_tenant, worker_tenants

from .memory_synthesis_contracts import (
    BrainSynthesisClient,
    MemorySynthesisCandidate,
    MemorySynthesisRequest,
    MemorySynthesisResult,
    SynthesisStatus,
)
from .memory_synthesis_extract import contains_pii, dedupe_candidates, extract_candidate_cells
from .memory_synthesis_observer import MemorySynthesisObserver
from .memory_synthesis_persistence import SynthesisPersistenceOutcome, persist_synthesis_candidates
from .memory_synthesis_preflight import embedding_preflight_result
from .memory_synthesis_support import (
    default_cli_tenant,
    rejected_result,
    reset_tenant_round_robin,
    runtime_request,
    update_synthesis_synapses,
    workflow_request_for_tenant,
    write_synthesis_dlq,
)


async def run_memory_synthesis(
    request: MemorySynthesisRequest | None = None,
    *,
    brain: BrainSynthesisClient | None = None,
    dlq_writer: DlqWriter | None = None,
) -> MemorySynthesisResult:
    """Run one gated Memory Synthesis batch."""
    from contextunity.worker.config import get_config

    cfg = get_config()
    req = runtime_request(request)
    run_uuid = uuid4()
    run_id = str(run_uuid)
    if not cfg.memory_synthesis_enabled:
        return MemorySynthesisResult(
            status="skipped",
            tenant_id=req.tenant_id,
            run_id=run_id,
            reason="disabled",
            dry_run=req.dry_run,
        )
    if req.trigger_mode != cfg.memory_synthesis_trigger_mode:
        return rejected_result(req, run_id, "trigger_mode_disabled")
    allowed_tenants = worker_tenants(cfg.worker_tenants)
    if is_reserved_worker_tenant(req.tenant_id, allow_documentation=False):
        return rejected_result(req, run_id, "reserved_tenant")
    if not allowed_tenants:
        return rejected_result(req, run_id, "worker_tenants_required")
    if req.tenant_id not in allowed_tenants:
        return rejected_result(req, run_id, "tenant_not_allowed")

    writer = dlq_writer or LocalFileDlqWriter(cfg.memory_synthesis_dlq_path)
    owned_client = None
    if brain is not None:
        client: BrainSynthesisClient = brain
    else:
        owned_client = create_brain_client(
            host=cfg.brain_url,
            allowed_tenants=(req.tenant_id,),
        )
        client = owned_client

    observer = (
        MemorySynthesisObserver(
            tenant_id=req.tenant_id,
            project_id=resolve_brain_project_id(),
            run_id=run_uuid,
            client=client,
            udb_enabled=cfg.memory_synthesis_udb_enabled,
            max_attempts=cfg.memory_synthesis_observer_max_attempts,
            max_steps=cfg.memory_synthesis_max_trace_steps,
        )
        if cfg.memory_synthesis_observability_enabled
        else None
    )

    try:
        result = await _execute_memory_synthesis(
            req=req,
            run_id=run_id,
            writer=writer,
            client=client,
            observer=observer,
            enqueue_concurrency=cfg.memory_synthesis_enqueue_concurrency,
            threshold_conversation_records=cfg.memory_synthesis_threshold_conversation_records,
        )
        if observer is not None:
            result = await observer.finalize(result, writer=writer)
        return result
    finally:
        if owned_client is not None:
            await owned_client.close()


def _post_persistence_result(
    req: MemorySynthesisRequest,
    run_id: str,
    *,
    status: SynthesisStatus,
    reason: str | None,
    conversation_records: int,
    candidates: int,
    accepted: int,
    duplicates: int,
    persistence: SynthesisPersistenceOutcome,
    dlq_events: int,
    q_updates: int = 0,
    deleted_conversation_records: int = 0,
    pruned_blackboard: int = 0,
) -> MemorySynthesisResult:
    """Build the shared post-persistence counters without hiding failure state."""
    return MemorySynthesisResult(
        status=status,
        tenant_id=req.tenant_id,
        run_id=run_id,
        reason=reason,
        conversation_records=conversation_records,
        candidates=candidates,
        accepted_cells=len(persistence.upserted),
        rejected_candidates=candidates - accepted,
        duplicate_candidates=duplicates,
        embedding_enqueued=persistence.embedding_enqueued,
        embedding_existing=persistence.embedding_existing,
        embedding_failed=persistence.embedding_failed,
        q_updates=q_updates,
        deleted_conversation_records=deleted_conversation_records,
        pruned_blackboard=pruned_blackboard,
        dlq_events=dlq_events,
    )


async def _execute_memory_synthesis(
    *,
    req: MemorySynthesisRequest,
    run_id: str,
    writer: DlqWriter,
    client: BrainSynthesisClient,
    observer: MemorySynthesisObserver | None,
    enqueue_concurrency: int,
    threshold_conversation_records: int,
) -> MemorySynthesisResult:
    """Execute a validated request against a caller-owned Brain port."""

    preflight = await embedding_preflight_result(
        client=client,
        writer=writer,
        tenant_id=req.tenant_id,
        run_id=run_id,
    )
    if preflight is not None:
        if observer is not None:
            observer.record_step(
                "memory-synthesis.embedding-preflight",
                status="failed",
                error_code="memory_synthesis.embedding_preflight_failed",
            )
        return preflight
    if observer is not None:
        observer.record_step("memory-synthesis.embedding-preflight")

    if req.trigger_mode == "threshold":
        try:
            stats = await client.get_conversation_history_stats(tenant_id=req.tenant_id)
        except Exception as exc:
            if observer is not None:
                observer.record_step(
                    "memory-synthesis.conversation-history-stats",
                    status="failed",
                    error_code="memory_synthesis.get_conversation_history_stats_failed",
                )
            await write_synthesis_dlq(
                writer,
                exc=exc,
                event_type="synthesis_failed",
                error_code="memory_synthesis.get_conversation_history_stats_failed",
                tenant_id=req.tenant_id,
                run_id=run_id,
                retryable=True,
                fault_class=UPSTREAM_FAULT,
                metadata={},
            )
            return MemorySynthesisResult(
                status="failed",
                tenant_id=req.tenant_id,
                run_id=run_id,
                reason="brain_unavailable",
                dlq_events=1,
            )
        if observer is not None:
            observer.record_step("memory-synthesis.conversation-history-stats")
        total = stats.total
        if total < threshold_conversation_records:
            return MemorySynthesisResult(
                status="skipped",
                tenant_id=req.tenant_id,
                run_id=run_id,
                reason="threshold_not_reached",
            )

    try:
        conversation_records = await client.query_conversation_history(
            tenant_id=req.tenant_id,
            projection="older_than",
            older_than_days=req.older_than_days,
            limit=req.batch_size,
        )
    except Exception as exc:
        if observer is not None:
            observer.record_step(
                "memory-synthesis.conversation-history-query",
                status="failed",
                error_code="memory_synthesis.query_conversation_history_failed",
            )
        await write_synthesis_dlq(
            writer,
            exc=exc,
            event_type="synthesis_failed",
            error_code="memory_synthesis.query_conversation_history_failed",
            tenant_id=req.tenant_id,
            run_id=run_id,
            retryable=True,
            fault_class=UPSTREAM_FAULT,
            metadata={"older_than_days": req.older_than_days, "batch_size": req.batch_size},
        )
        return MemorySynthesisResult(
            status="failed",
            tenant_id=req.tenant_id,
            run_id=run_id,
            reason="brain_unavailable",
            dlq_events=1,
        )

    if any(record.tenant_id != req.tenant_id for record in conversation_records):
        if observer is not None:
            observer.record_step(
                "memory-synthesis.conversation-history-query",
                status="failed",
                error_code="memory_synthesis.conversation_provenance_mismatch",
            )
        await write_synthesis_dlq(
            writer,
            exc=ValueError("conversation history provenance rejected"),
            event_type="policy_rejection",
            error_code="memory_synthesis.conversation_provenance_mismatch",
            tenant_id=req.tenant_id,
            run_id=run_id,
            retryable=False,
            fault_class=POLICY_FAULT,
            metadata={},
        )
        return MemorySynthesisResult(
            status="rejected",
            tenant_id=req.tenant_id,
            run_id=run_id,
            reason="conversation_provenance_mismatch",
            dlq_events=1,
        )
    if observer is not None:
        observer.record_step("memory-synthesis.conversation-history-query")

    candidates, duplicates = dedupe_candidates(extract_candidate_cells(conversation_records, tenant_id=req.tenant_id))
    accepted: list[MemorySynthesisCandidate] = []
    dlq_events = 0
    for candidate in candidates:
        if contains_pii(candidate.content):
            await write_synthesis_dlq(
                writer,
                exc=ValueError("memory synthesis candidate rejected by PII policy"),
                event_type="policy_rejection",
                error_code="memory_synthesis.policy_rejected",
                tenant_id=req.tenant_id,
                run_id=run_id,
                retryable=False,
                fault_class=POLICY_FAULT,
                content_hash=candidate.content_hash,
                metadata={
                    "fact_key": candidate.fact_key,
                    "source_conversation_record_ids": str_list_as_json(candidate.source_conversation_record_ids),
                },
            )
            dlq_events += 1
            continue
        accepted.append(candidate)

    if observer is not None:
        observer.record_step("memory-synthesis.policy-redaction")

    if req.dry_run:
        return MemorySynthesisResult(
            status="completed",
            tenant_id=req.tenant_id,
            run_id=run_id,
            conversation_records=len(conversation_records),
            candidates=len(candidates),
            accepted_cells=len(accepted),
            rejected_candidates=len(candidates) - len(accepted),
            duplicate_candidates=duplicates,
            dlq_events=dlq_events,
            dry_run=True,
        )

    persistence = await persist_synthesis_candidates(
        client=client,
        writer=writer,
        candidates=accepted,
        tenant_id=req.tenant_id,
        run_id=run_id,
        concurrency=enqueue_concurrency,
    )
    dlq_events += persistence.dlq_events
    upserted = persistence.upserted
    if observer is not None:
        observer.record_step(
            "memory-synthesis.braincell-persistence",
            status="failed" if persistence.failure_reason is not None else "succeeded",
            error_code=(
                f"memory_synthesis.{persistence.failure_reason}" if persistence.failure_reason is not None else None
            ),
        )
    if persistence.failure_reason is not None:
        return _post_persistence_result(
            req,
            run_id,
            status="partial_failure",
            reason=persistence.failure_reason,
            conversation_records=len(conversation_records),
            candidates=len(candidates),
            accepted=len(accepted),
            duplicates=duplicates,
            persistence=persistence,
            dlq_events=dlq_events,
        )

    q_updates = 0
    try:
        q_updates = await update_synthesis_synapses(client, upserted, run_id)
    except Exception as exc:
        if observer is not None:
            observer.record_step(
                "memory-synthesis.synapse-q-update",
                status="failed",
                error_code="memory_synthesis.update_synapse_q_failed",
            )
        await write_synthesis_dlq(
            writer,
            exc=exc,
            event_type="synthesis_failed",
            error_code="memory_synthesis.update_synapse_q_failed",
            tenant_id=req.tenant_id,
            run_id=run_id,
            retryable=True,
            fault_class=UPSTREAM_FAULT,
            metadata={
                "upserted_cells": len(upserted),
                "source_synapse_ids": str_list_as_json(
                    sorted({sid for item in upserted for sid in item.source_synapse_ids})
                ),
            },
        )
        return _post_persistence_result(
            req,
            run_id,
            status="partial_failure",
            reason="update_synapse_q_failed",
            conversation_records=len(conversation_records),
            candidates=len(candidates),
            accepted=len(accepted),
            duplicates=duplicates,
            persistence=persistence,
            q_updates=0,
            dlq_events=dlq_events + 1,
        )
    if observer is not None:
        observer.record_step("memory-synthesis.synapse-q-update")

    accepted_conversation_record_ids = sorted(
        {conversation_record_id for item in upserted for conversation_record_id in item.source_conversation_record_ids}
    )
    deleted = 0
    if accepted_conversation_record_ids and dlq_events == 0:
        try:
            record_ids = [UUID(record_id) for record_id in accepted_conversation_record_ids]
            cutoff = datetime.now(UTC) - timedelta(days=req.older_than_days)
            receipt = await client.apply_conversation_retention(
                tenant_id=req.tenant_id,
                record_ids=record_ids,
                cutoff=cutoff,
                hold_evidence_hash=conversation_retention_evidence_hash(
                    tenant_id=req.tenant_id,
                    cutoff=cutoff,
                    record_ids=record_ids,
                ),
            )
            deleted = receipt.deleted_count
        except Exception as exc:
            if observer is not None:
                observer.record_step(
                    "memory-synthesis.conversation-retention",
                    status="failed",
                    error_code="memory_synthesis.apply_conversation_retention_failed",
                )
            await write_synthesis_dlq(
                writer,
                exc=exc,
                event_type="synthesis_failed",
                error_code="memory_synthesis.apply_conversation_retention_failed",
                tenant_id=req.tenant_id,
                run_id=run_id,
                retryable=True,
                fault_class=UPSTREAM_FAULT,
                metadata={"conversation_record_ids": str_list_as_json(accepted_conversation_record_ids)},
            )
            return _post_persistence_result(
                req,
                run_id,
                status="partial_failure",
                reason="apply_conversation_retention_failed",
                conversation_records=len(conversation_records),
                candidates=len(candidates),
                accepted=len(accepted),
                duplicates=duplicates,
                persistence=persistence,
                q_updates=q_updates,
                dlq_events=dlq_events + 1,
            )
        if observer is not None:
            observer.record_step("memory-synthesis.conversation-retention")

    pruned = 0
    if req.prune_blackboard and dlq_events == 0:
        try:
            pruned = await client.prune_expired_blackboard(tenant_id=req.tenant_id)
        except Exception as exc:
            if observer is not None:
                observer.record_step(
                    "memory-synthesis.blackboard-prune",
                    status="failed",
                    error_code="memory_synthesis.prune_blackboard_failed",
                )
            await write_synthesis_dlq(
                writer,
                exc=exc,
                event_type="synthesis_failed",
                error_code="memory_synthesis.prune_blackboard_failed",
                tenant_id=req.tenant_id,
                run_id=run_id,
                retryable=True,
                fault_class=UPSTREAM_FAULT,
                metadata={},
            )
            return _post_persistence_result(
                req,
                run_id,
                status="partial_failure",
                reason="prune_blackboard_failed",
                conversation_records=len(conversation_records),
                candidates=len(candidates),
                accepted=len(accepted),
                duplicates=duplicates,
                persistence=persistence,
                q_updates=q_updates,
                deleted_conversation_records=deleted,
                dlq_events=dlq_events + 1,
            )
        if observer is not None:
            observer.record_step("memory-synthesis.blackboard-prune")

    return _post_persistence_result(
        req,
        run_id,
        status="completed",
        reason=None,
        conversation_records=len(conversation_records),
        candidates=len(candidates),
        accepted=len(accepted),
        duplicates=duplicates,
        persistence=persistence,
        q_updates=q_updates,
        deleted_conversation_records=deleted,
        pruned_blackboard=pruned,
        dlq_events=dlq_events,
    )


def run_to_wire(result: MemorySynthesisResult) -> ContextUnitPayload:
    """Return a JSON-serializable wire dict for Temporal and CLI callers."""
    return result.model_dump(mode="json")


__all__ = [
    "default_cli_tenant",
    "reset_tenant_round_robin",
    "run_memory_synthesis",
    "run_to_wire",
    "workflow_request_for_tenant",
]
