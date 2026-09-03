"""Runtime orchestration and fire-and-forget scheduling for auto-extraction."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.braincell_identity import exact_content_fingerprint
from contextunity.core.exceptions import ConfigurationError, ContextUnityError, SecurityError
from contextunity.core.narrowing import as_str, str_list_as_json
from contextunity.core.sdk.conversation import (
    conversation_record_ref_to_wire,
)
from contextunity.core.tenant_policy import is_project_tenant
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue
from pydantic import ValidationError

from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.cortex.compiler.platform_tools.brain.client import (
    BrainClientProtocol,
    get_brain_client,
)
from contextunity.router.cortex.types import GraphState, RegisteredProjectConfig

from .auto_extract_contracts import (
    AutoExtractJob,
    AutoExtractResult,
    AutoExtractTrigger,
    CandidateExtractor,
    ConversationMessage,
    ExtractedCellCandidate,
    compute_content_hash,
    compute_conversation_hash,
)
from .auto_extract_coordination import (
    reset_auto_extract_coordinator,
)
from .auto_extract_events import emit_auto_extract_event, write_auto_extract_dlq
from .auto_extract_extraction import extract_candidates, select_extraction_model
from .auto_extract_policy import (
    ResolvedAutoExtractPolicy,
    resolve_auto_extract_policy,
    trigger_enabled,
)
from .auto_extract_runtime import (
    AutoExtractRuntimePorts,
    default_auto_extract_runtime_ports,
    drain_auto_extract_background_tasks,
    maybe_schedule_auto_extract,
)
from .auto_extract_user_turn import maybe_schedule_auto_extract_on_user_turn
from .policy import policy_filter_candidate

logger = get_contextunit_logger(__name__)
_EXTRACT_RECOVERABLE: tuple[type[BaseException], ...] = (
    OSError,
    TimeoutError,
    ConnectionError,
    RuntimeError,
    ValueError,
    TypeError,
    ValidationError,
    ConfigurationError,
    ContextUnityError,
    SecurityError,
)
AUTO_EXTRACT_RECOVERABLE = _EXTRACT_RECOVERABLE


async def run_auto_extract(
    job: AutoExtractJob,
    *,
    access_token: ContextToken,
    policy: ResolvedAutoExtractPolicy,
    brain_client: BrainClientProtocol | None = None,
    extractor: CandidateExtractor | None = None,
    project_config: RegisteredProjectConfig | None = None,
    federated_binding: FederatedBindingContext | None = None,
    invocation_state: GraphState | None = None,
    emit_terminal_event: Callable[[str, JsonDict], Awaitable[None]] | None = None,
) -> AutoExtractResult:
    """Persist policy-approved candidates and enqueue enrichment without blocking responses."""
    event_emitter = emit_terminal_event or emit_auto_extract_event
    if not is_project_tenant(job.tenant_id):
        logger.debug("auto_extract: refusing reserved tenant writes")
        return {"accepted": 0, "skipped": True, "reason": "reserved_tenant_forbidden"}
    model_id, selection = await select_extraction_model(
        tenant_id=job.tenant_id,
        policy=policy,
        brain_client=None,
        project_config=project_config,
        federated_binding=federated_binding,
    )
    if model_id is None:
        if selection is not None and selection.reason != "cost_aware_disabled":
            metadata = selection.to_metadata()
            await event_emitter(
                as_str(metadata.get("event_type")) or "router.model.selected", metadata
            )
        await write_auto_extract_dlq(
            None,
            event_type="model_selection_failed",
            error_code="extract.model_selection_failed",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id_wire,
            conversation_record_id=job.conversation_record_id,
            retryable=False,
            metadata={
                "budget_usd": policy.max_cost_usd,
                "selection": selection.to_metadata() if selection else {},
            },
            emit_terminal_event=event_emitter,
        )
        reason = selection.reason if selection is not None else "model_selection_failed"
        return {"accepted": 0, "skipped": True, "reason": reason}
    client = brain_client or get_brain_client(job.tenant_id, access_token)
    model_id, selection = await select_extraction_model(
        tenant_id=job.tenant_id,
        policy=policy,
        brain_client=client,
        project_config=project_config,
        federated_binding=federated_binding,
    )
    if selection is not None and selection.reason != "cost_aware_disabled":
        metadata = selection.to_metadata()
        await event_emitter(as_str(metadata.get("event_type")) or "router.model.selected", metadata)
    if model_id is None:
        await write_auto_extract_dlq(
            None,
            event_type="model_selection_failed",
            error_code="extract.model_selection_failed",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id_wire,
            conversation_record_id=job.conversation_record_id,
            retryable=False,
            metadata={
                "budget_usd": policy.max_cost_usd,
                "selection": selection.to_metadata() if selection else {},
            },
            emit_terminal_event=event_emitter,
        )
        reason = selection.reason if selection is not None else "model_selection_failed"
        return {"accepted": 0, "skipped": True, "reason": reason}
    try:
        candidates = await extract_candidates(
            job.messages,
            model_id=model_id,
            tenant_id=job.tenant_id,
            user_id=job.user_id,
            conversation_record_ref=job.conversation_record_ref,
            extractor=extractor,
            invocation_state=invocation_state,
        )
    except _EXTRACT_RECOVERABLE as exc:
        await write_auto_extract_dlq(
            exc,
            event_type="auto_extract_failed",
            error_code="extract.model_failed",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id_wire,
            conversation_record_id=job.conversation_record_id,
            emit_terminal_event=event_emitter,
        )
        return {"accepted": 0, "failed": True}
    accepted: list[ContextUnitPayload] = []
    write_attempts = 0
    write_failures = 0
    for candidate in candidates[: policy.max_facts_per_extraction]:
        if candidate.confidence < policy.confidence_threshold:
            continue
        write_attempts += 1
        verdict = policy_filter_candidate(
            content=candidate.content,
            tenant_id=job.tenant_id,
            source_tenant_id=candidate.source_tenant_id,
        )
        if not verdict.allowed:
            await write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.policy_rejected",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                retryable=False,
                metadata={"reason": verdict.reason or "policy_rejected"},
                emit_terminal_event=event_emitter,
            )
            continue
        source_refs = candidate.source_conversation_record_refs or [job.conversation_record_ref]
        if any(ref.tenant_id != job.tenant_id for ref in source_refs):
            await write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.conversation_ref_tenant_mismatch",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                retryable=False,
                emit_terminal_event=event_emitter,
            )
            continue
        conversation_evidence: list[JsonValue] = []
        for ref in source_refs:
            wire = conversation_record_ref_to_wire(ref)
            conversation_evidence.append(
                {
                    "record_id": wire["record_id"],
                    "tenant_id": wire["tenant_id"],
                    "source_hash": wire["source_hash"],
                    "graph_run_id": wire["graph_run_id"],
                    "idempotency_key": wire["idempotency_key"],
                }
            )
        metadata: JsonDict = {
            "graph_run_id": job.graph_run_id_wire,
            "evidence": str_list_as_json([str(ref.record_id) for ref in source_refs]),
            "conversation_evidence": conversation_evidence,
            "synapse_evidence": str_list_as_json(
                list(dict.fromkeys([*candidate.source_synapse_ids, *job.source_synapse_ids]))
            ),
            "conversation_hash": job.conversation_hash,
            "fact_key": candidate.content_hash,
            "fact_value": candidate.content,
            "content_fingerprint": exact_content_fingerprint(
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                cell_kind=candidate.cell_kind,
                content=candidate.content,
            ),
        }
        try:
            stored = await client.upsert_cell(
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                cell_kind=candidate.cell_kind,
                content=candidate.content,
                source_type="auto_extract",
                source_ref=job.conversation_record_id,
                content_hash=candidate.content_hash,
                confidence=candidate.confidence,
                metadata=metadata,
            )
        except _EXTRACT_RECOVERABLE as exc:
            write_failures += 1
            await write_auto_extract_dlq(
                exc,
                event_type="braincell_write_failed",
                error_code="extract.brain_unavailable",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                emit_terminal_event=event_emitter,
            )
            continue
        accepted.append(stored)
        cell_id = stored.get("id")
        if isinstance(cell_id, str):
            try:
                await client.enqueue_cell_embedding(
                    tenant_id=job.tenant_id,
                    cell_id=cell_id,
                    content_hash=candidate.content_hash,
                )
            except _EXTRACT_RECOVERABLE as exc:
                await write_auto_extract_dlq(
                    exc,
                    event_type="embedding_enqueue_failed",
                    error_code="extract.embedding_enqueue_failed",
                    tenant_id=job.tenant_id,
                    graph_run_id=job.graph_run_id_wire,
                    conversation_record_id=job.conversation_record_id,
                    emit_terminal_event=event_emitter,
                )
    try:
        await client.record_synapse(
            tenant_id=job.tenant_id,
            agent_id="router:auto_extract",
            action_type="memory_extract",
            action_data={
                "model_id": model_id,
                "accepted": len(accepted),
                "conversation_hash": job.conversation_hash,
            },
            graph_run_id=job.graph_run_id_wire,
            node_id="auto_extract",
            node_name="auto_extract",
            node_role="worker",
            scope_path=f"{job.tenant_id}.auto_extract",
            context_summary=f"auto_extract model={model_id} accepted={len(accepted)}",
            status="active",
            q_action=0.75 if accepted else 0.35,
            q_hypothesis=0.5,
            q_relevance=0.5,
            metadata={"phase": 3, "source": "auto_extract", "model_id": model_id},
        )
    except _EXTRACT_RECOVERABLE:
        logger.warning(
            "auto_extract: failed to record memory_extract synapse for model=%s",
            model_id,
            exc_info=True,
        )
    if write_attempts > 0 and write_failures == write_attempts:
        return {
            "accepted": 0,
            "failed": True,
            "reason": "braincell_write_failed",
            "model_id": model_id,
        }
    completed: JsonDict = {
        "tenant_id": job.tenant_id,
        "graph_run_id": job.graph_run_id_wire,
        "accepted": len(accepted),
        "model_id": model_id,
    }
    if selection is not None:
        completed["model_selection"] = selection.to_metadata()
    await event_emitter("router.memory.auto_extract.completed", completed)
    return {"accepted": len(accepted), "model_id": model_id}


__all__ = [
    "AutoExtractJob",
    "AutoExtractRuntimePorts",
    "AutoExtractTrigger",
    "ConversationMessage",
    "ExtractedCellCandidate",
    "ResolvedAutoExtractPolicy",
    "compute_content_hash",
    "compute_conversation_hash",
    "default_auto_extract_runtime_ports",
    "extract_candidates",
    "emit_auto_extract_event",
    "drain_auto_extract_background_tasks",
    "maybe_schedule_auto_extract",
    "maybe_schedule_auto_extract_on_user_turn",
    "reset_auto_extract_coordinator",
    "resolve_auto_extract_policy",
    "run_auto_extract",
    "select_extraction_model",
    "trigger_enabled",
    "write_auto_extract_dlq",
]
