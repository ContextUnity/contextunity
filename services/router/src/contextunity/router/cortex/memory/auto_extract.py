"""Runtime orchestration and fire-and-forget scheduling for auto-extraction."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.braincell_identity import exact_content_fingerprint
from contextunity.core.exceptions import ConfigurationError, ContextUnityError, SecurityError
from contextunity.core.faults import fault_event
from contextunity.core.narrowing import as_int, as_str, str_list_as_json
from contextunity.core.sdk.conversation import (
    ConversationRecordRef,
    conversation_record_ref_to_wire,
)
from contextunity.core.tenant_policy import is_project_tenant
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue
from langchain_core.callbacks import dispatch_custom_event
from pydantic import ValidationError

from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event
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
    get_auto_extract_coordinator,
    reset_auto_extract_coordinator,
)
from .auto_extract_extraction import extract_candidates, select_extraction_model
from .auto_extract_policy import (
    ResolvedAutoExtractPolicy,
    messages_from_state,
    resolve_auto_extract_policy,
    skip_reason_for_extract,
    synapse_ids_from_state,
    trigger_enabled,
)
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
_MAX_BACKGROUND_TASKS = 512
_background_tasks: set[asyncio.Task[object]] = set()


async def drain_auto_extract_background_tasks() -> None:
    """Await in-flight background tasks for tests."""
    tasks = list(_background_tasks)
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


async def _emit_auto_extract_event(event_type: str, payload: JsonDict) -> None:
    try:
        dispatch_custom_event(event_type, payload)
    except RuntimeError:
        pass


async def _write_auto_extract_dlq(
    exc: BaseException | None,
    *,
    event_type: str,
    error_code: str,
    tenant_id: str,
    graph_run_id: str | None,
    conversation_record_id: str | None,
    retryable: bool = True,
    metadata: JsonDict | None = None,
) -> None:
    event = fault_event(
        exc or Exception(error_code),
        event_type=event_type,
        error_code=error_code,
        tenant_id=tenant_id,
        graph_run_id=graph_run_id,
        service="ContextRouter",
        component="auto_extract",
        phase=3,
        retryable=retryable,
        ref_kind="conversation_record" if conversation_record_id else None,
        ref_id=conversation_record_id,
        metadata=metadata or {},
    )
    await _emit_auto_extract_event(event_type, event)
    await write_router_dlq_event(event)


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
) -> AutoExtractResult:
    """Persist policy-approved candidates and enqueue enrichment without blocking responses."""
    if not is_project_tenant(job.tenant_id):
        logger.debug("auto_extract: refusing reserved tenant writes")
        return {"accepted": 0, "skipped": True, "reason": "reserved_tenant_forbidden"}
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
        await _emit_auto_extract_event(
            as_str(metadata.get("event_type")) or "router.model.selected", metadata
        )
    if model_id is None:
        await _write_auto_extract_dlq(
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
        await _write_auto_extract_dlq(
            exc,
            event_type="auto_extract_failed",
            error_code="extract.model_failed",
            tenant_id=job.tenant_id,
            graph_run_id=job.graph_run_id_wire,
            conversation_record_id=job.conversation_record_id,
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
            await _write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.policy_rejected",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                retryable=False,
                metadata={"reason": verdict.reason or "policy_rejected"},
            )
            continue
        source_refs = candidate.source_conversation_record_refs or [job.conversation_record_ref]
        if any(ref.tenant_id != job.tenant_id for ref in source_refs):
            await _write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.conversation_ref_tenant_mismatch",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                retryable=False,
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
            await _write_auto_extract_dlq(
                exc,
                event_type="braincell_write_failed",
                error_code="extract.brain_unavailable",
                tenant_id=job.tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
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
                await _write_auto_extract_dlq(
                    exc,
                    event_type="embedding_enqueue_failed",
                    error_code="extract.embedding_enqueue_failed",
                    tenant_id=job.tenant_id,
                    graph_run_id=job.graph_run_id_wire,
                    conversation_record_id=job.conversation_record_id,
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
    await _emit_auto_extract_event("router.memory.auto_extract.completed", completed)
    return {"accepted": len(accepted), "model_id": model_id}


def _track_background_task(task: asyncio.Task[object]) -> None:
    _background_tasks.add(task)

    def _done(completed: asyncio.Task[object]) -> None:
        _background_tasks.discard(completed)
        try:
            completed.result()
        except Exception:  # graceful-degrade: callback observes already-detached task failures
            logger.exception("auto_extract background task failed")

    task.add_done_callback(_done)


def _schedule_background(coro: Coroutine[object, object, object]) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.debug("auto_extract: no running loop; skipping background schedule")
        coro.close()
        return
    if len(_background_tasks) >= _MAX_BACKGROUND_TASKS:
        logger.error(
            "auto_extract: background task queue full (%s); dropping job", _MAX_BACKGROUND_TASKS
        )
        coro.close()
        return
    _track_background_task(loop.create_task(coro))


def maybe_schedule_auto_extract_on_user_turn(*, state: GraphState) -> None:
    """Persist the user turn, then schedule extraction from its durable ref."""
    messages = messages_from_state(state)
    if not messages:
        return

    async def _append_and_schedule() -> None:
        from contextunity.router.core.conversation_history import (
            append_router_conversation_record,
        )
        from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
            resolve_tenant_and_token,
        )

        try:
            tenant_id, access_token = resolve_tenant_and_token(state, binding="auto_extract")
            if not access_token.user_id:
                return
            last_message = messages[-1]
            ref = await append_router_conversation_record(
                get_brain_client(tenant_id, access_token),
                tenant_id=tenant_id,
                user_id=access_token.user_id,
                session_id=str(state.get("session_id") or "") or None,
                content=last_message.content,
                role="user",
                kind="message",
                graph_run_id=state.get("trace_id"),
                idempotency_key=(
                    "router:user-turn:"
                    + compute_conversation_hash(messages).removeprefix("sha256:")
                ),
            )
        except _EXTRACT_RECOVERABLE as exc:
            tenant_id = as_str(state.get("tenant_id")) or "unknown"
            await _write_auto_extract_dlq(
                exc,
                event_type="conversation_append_failed",
                error_code="extract.conversation_append_failed",
                tenant_id=tenant_id,
                graph_run_id=as_str(state.get("trace_id")) or None,
                conversation_record_id=None,
            )
            return
        maybe_schedule_auto_extract(
            state=state,
            conversation_record_ref=ref,
            trigger="user_message",
        )

    _schedule_background(_append_and_schedule())


def maybe_schedule_auto_extract(
    *,
    state: GraphState,
    conversation_record_ref: ConversationRecordRef,
    trigger: AutoExtractTrigger = "graph_completion",
) -> None:
    """Validate state and schedule a non-blocking auto-extract run."""
    from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
        resolve_tenant_and_token,
    )

    binding = "brain_memory_write" if trigger == "graph_completion" else "auto_extract"
    try:
        tenant_id, access_token = resolve_tenant_and_token(state, binding=binding)
    except SecurityError:
        logger.debug("auto_extract: tenant resolution failed; skipping schedule")
        return
    if not is_project_tenant(tenant_id):
        logger.debug("auto_extract: reserved tenant is not eligible for scheduling")
        return
    if conversation_record_ref.tenant_id != tenant_id:
        _schedule_background(
            _write_auto_extract_dlq(
                None,
                event_type="policy_rejection",
                error_code="extract.conversation_ref_tenant_mismatch",
                tenant_id=tenant_id,
                graph_run_id=(
                    str(conversation_record_ref.graph_run_id)
                    if conversation_record_ref.graph_run_id
                    else None
                ),
                conversation_record_id=str(conversation_record_ref.record_id),
                retryable=False,
            )
        )
        return
    policy = resolve_auto_extract_policy(state=state)
    messages = messages_from_state(state)
    user_id = access_token.user_id
    if not policy.enabled or len(messages) < policy.min_messages or not user_id:
        return
    conversation_hash = compute_conversation_hash(messages)
    reason = skip_reason_for_extract(trigger=trigger, policy=policy)
    if reason is not None:
        _schedule_background(
            _emit_auto_extract_event(
                "router.memory.auto_extract.skipped",
                {
                    "tenant_id": tenant_id,
                    "reason": reason,
                    "conversation_hash": conversation_hash,
                    "trigger": trigger,
                },
            )
        )
        return
    job = AutoExtractJob(
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=str(state.get("session_id") or ""),
        graph_run_id=conversation_record_ref.graph_run_id,
        conversation_record_ref=conversation_record_ref,
        messages=messages,
        conversation_hash=conversation_hash,
        source_synapse_ids=synapse_ids_from_state(state),
    )

    async def _runner() -> None:
        from contextunity.router.conductor.federated import federated_binding_from_state
        from contextunity.router.cortex.config_resolution import metadata_project_config

        try:
            coordinator = get_auto_extract_coordinator()
            decision = await coordinator.acquire(
                trigger=trigger,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_hash=conversation_hash,
                hash_dedup=policy.graph_completion_hash_dedup,
                cooldown_seconds=policy.user_message_cooldown_seconds,
                lease_seconds=policy.coordination_lease_seconds,
            )
        except _EXTRACT_RECOVERABLE as exc:
            await _write_auto_extract_dlq(
                exc,
                event_type="auto_extract_coordination_unavailable",
                error_code="extract.coordination_unavailable",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
            )
            return
        lease = decision.lease
        if lease is None:
            await _emit_auto_extract_event(
                "router.memory.auto_extract.skipped",
                {
                    "tenant_id": tenant_id,
                    "reason": decision.reason or "coordination_rejected",
                    "conversation_hash": conversation_hash,
                    "trigger": trigger,
                },
            )
            return
        await _emit_auto_extract_event(
            "router.memory.auto_extract.scheduled",
            {
                "tenant_id": tenant_id,
                "graph_run_id": job.graph_run_id_wire,
                "conversation_record_id": str(conversation_record_ref.record_id),
                "trigger": trigger,
            },
        )
        success = False
        try:
            result = await run_auto_extract(
                job,
                access_token=access_token,
                policy=policy,
                project_config=metadata_project_config(state),
                federated_binding=federated_binding_from_state(state),
                invocation_state=state,
            )
        except (
            Exception
        ) as exc:  # graceful-degrade: background extraction never fails user response
            await _write_auto_extract_dlq(
                exc,
                event_type="auto_extract_failed",
                error_code="extract.background_failed",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
            )
        else:
            success = (
                not result.get("skipped")
                and not result.get("failed")
                and (trigger == "user_message" or as_int(result.get("accepted")) > 0)
            )
        try:
            finalized = await coordinator.complete(lease, success=success)
            if not finalized:
                raise RuntimeError("auto-extract coordination lease ownership was lost")
        except _EXTRACT_RECOVERABLE as exc:
            await _write_auto_extract_dlq(
                exc,
                event_type="auto_extract_coordination_finalize_failed",
                error_code="extract.coordination_finalize_failed",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
            )

    _schedule_background(_runner())


__all__ = [
    "AutoExtractJob",
    "AutoExtractTrigger",
    "ConversationMessage",
    "ExtractedCellCandidate",
    "ResolvedAutoExtractPolicy",
    "compute_content_hash",
    "compute_conversation_hash",
    "extract_candidates",
    "drain_auto_extract_background_tasks",
    "maybe_schedule_auto_extract",
    "maybe_schedule_auto_extract_on_user_turn",
    "reset_auto_extract_coordinator",
    "resolve_auto_extract_policy",
    "run_auto_extract",
    "select_extraction_model",
    "trigger_enabled",
]
