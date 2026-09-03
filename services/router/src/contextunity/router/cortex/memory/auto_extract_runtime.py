"""Public scheduling ports and runtime orchestration for auto-extraction."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Protocol

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import (
    ConfigurationError,
    ContextUnityError,
    SecurityError,
)
from contextunity.core.narrowing import as_int
from contextunity.core.sdk.conversation import ConversationRecordRef
from contextunity.core.tenant_policy import is_project_tenant
from contextunity.core.types import JsonDict
from pydantic import ValidationError

from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.cortex.types import GraphState, RegisteredProjectConfig

from .auto_extract_contracts import (
    AutoExtractJob,
    AutoExtractResult,
    AutoExtractTrigger,
    compute_conversation_hash,
)
from .auto_extract_coordination import ExtractionCoordinator, get_auto_extract_coordinator
from .auto_extract_policy import (
    ResolvedAutoExtractPolicy,
    messages_from_state,
    resolve_auto_extract_policy,
    skip_reason_for_extract,
    synapse_ids_from_state,
)

logger = get_contextunit_logger(__name__)
_MAX_BACKGROUND_TASKS = 512
_background_tasks: set[asyncio.Task[object]] = set()
_SCHEDULER_RECOVERABLE: tuple[type[BaseException], ...] = (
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


class AutoExtractRunner(Protocol):
    def __call__(
        self,
        job: AutoExtractJob,
        *,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        project_config: RegisteredProjectConfig | None,
        federated_binding: FederatedBindingContext | None,
        invocation_state: GraphState,
        emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]],
    ) -> Awaitable[AutoExtractResult]: ...


class AutoExtractCoordinatorProvider(Protocol):
    def __call__(self) -> ExtractionCoordinator: ...


class AutoExtractConversationAppender(Protocol):
    """Persist a user turn before scheduling extraction from its durable ref."""

    def __call__(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: str | None,
        content: str,
        graph_run_id: str | None,
        idempotency_key: str,
        access_token: ContextToken,
    ) -> Awaitable[ConversationRecordRef]: ...


@dataclass(frozen=True, slots=True)
class AutoExtractRuntimePorts:
    """Explicit public collaborators for non-blocking auto-extract scheduling."""

    schedule_background: Callable[[Coroutine[object, object, object]], None]
    emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]]
    run_extraction: AutoExtractRunner
    coordinator_provider: AutoExtractCoordinatorProvider
    append_conversation: AutoExtractConversationAppender


def _track_background_task(task: asyncio.Task[object]) -> None:
    _background_tasks.add(task)

    def _done(completed: asyncio.Task[object]) -> None:
        _background_tasks.discard(completed)
        try:
            completed.result()
        except Exception:  # graceful-degrade: callback observes detached task failures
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


async def drain_auto_extract_background_tasks() -> None:
    """Await all production background tasks without cancelling live work."""
    while _background_tasks:
        await asyncio.gather(*tuple(_background_tasks), return_exceptions=True)


async def _default_run_extraction(
    job: AutoExtractJob,
    *,
    access_token: ContextToken,
    policy: ResolvedAutoExtractPolicy,
    project_config: RegisteredProjectConfig | None,
    federated_binding: FederatedBindingContext | None,
    invocation_state: GraphState,
    emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]],
) -> AutoExtractResult:
    from .auto_extract import run_auto_extract

    return await run_auto_extract(
        job,
        access_token=access_token,
        policy=policy,
        project_config=project_config,
        federated_binding=federated_binding,
        invocation_state=invocation_state,
        emit_terminal_event=emit_terminal_event,
    )


async def _default_append_conversation(
    *,
    tenant_id: str,
    user_id: str,
    session_id: str | None,
    content: str,
    graph_run_id: str | None,
    idempotency_key: str,
    access_token: ContextToken,
) -> ConversationRecordRef:
    from contextunity.router.core.conversation_history import append_router_conversation_record
    from contextunity.router.cortex.compiler.platform_tools.brain.client import get_brain_client

    return await append_router_conversation_record(
        get_brain_client(tenant_id, access_token),
        tenant_id=tenant_id,
        user_id=user_id,
        session_id=session_id,
        content=content,
        role="user",
        kind="message",
        graph_run_id=graph_run_id,
        idempotency_key=idempotency_key,
    )


async def _default_emit_terminal_event(event_type: str, payload: JsonDict) -> None:
    from .auto_extract import emit_auto_extract_event

    await emit_auto_extract_event(event_type, payload)


def default_auto_extract_runtime_ports() -> AutoExtractRuntimePorts:
    """Build production defaults lazily, preserving existing runtime behavior."""
    return AutoExtractRuntimePorts(
        schedule_background=_schedule_background,
        emit_terminal_event=_default_emit_terminal_event,
        run_extraction=_default_run_extraction,
        coordinator_provider=get_auto_extract_coordinator,
        append_conversation=_default_append_conversation,
    )


async def _write_scheduler_dlq(
    exc: BaseException | None,
    *,
    event_type: str,
    error_code: str,
    tenant_id: str,
    graph_run_id: str | None,
    conversation_record_id: str | None,
    retryable: bool = True,
    emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]],
) -> None:
    from .auto_extract import write_auto_extract_dlq

    await write_auto_extract_dlq(
        exc,
        event_type=event_type,
        error_code=error_code,
        tenant_id=tenant_id,
        graph_run_id=graph_run_id,
        conversation_record_id=conversation_record_id,
        retryable=retryable,
        emit_terminal_event=emit_terminal_event,
    )


def maybe_schedule_auto_extract(
    *,
    state: GraphState,
    conversation_record_ref: ConversationRecordRef,
    trigger: AutoExtractTrigger = "graph_completion",
    ports: AutoExtractRuntimePorts | None = None,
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
        runtime = ports or default_auto_extract_runtime_ports()
        runtime.schedule_background(
            _write_scheduler_dlq(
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
                emit_terminal_event=runtime.emit_terminal_event,
            )
        )
        return
    policy = resolve_auto_extract_policy(state=state)
    messages = messages_from_state(state)
    user_id = access_token.user_id
    if not policy.enabled or len(messages) < policy.min_messages or not user_id:
        return
    runtime = ports or default_auto_extract_runtime_ports()
    conversation_hash = compute_conversation_hash(messages)
    reason = skip_reason_for_extract(trigger=trigger, policy=policy)
    if reason is not None:
        runtime.schedule_background(
            runtime.emit_terminal_event(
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
            coordinator = runtime.coordinator_provider()
            decision = await coordinator.acquire(
                trigger=trigger,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_hash=conversation_hash,
                hash_dedup=policy.graph_completion_hash_dedup,
                cooldown_seconds=policy.user_message_cooldown_seconds,
                lease_seconds=policy.coordination_lease_seconds,
            )
        except _SCHEDULER_RECOVERABLE as exc:
            await _write_scheduler_dlq(
                exc,
                event_type="auto_extract_coordination_unavailable",
                error_code="extract.coordination_unavailable",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                emit_terminal_event=runtime.emit_terminal_event,
            )
            return
        lease = decision.lease
        if lease is None:
            await runtime.emit_terminal_event(
                "router.memory.auto_extract.skipped",
                {
                    "tenant_id": tenant_id,
                    "reason": decision.reason or "coordination_rejected",
                    "conversation_hash": conversation_hash,
                    "trigger": trigger,
                },
            )
            return
        await runtime.emit_terminal_event(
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
            result = await runtime.run_extraction(
                job,
                access_token=access_token,
                policy=policy,
                project_config=metadata_project_config(state),
                federated_binding=federated_binding_from_state(state),
                invocation_state=state,
                emit_terminal_event=runtime.emit_terminal_event,
            )
        except Exception as exc:
            await _write_scheduler_dlq(
                exc,
                event_type="auto_extract_failed",
                error_code="extract.background_failed",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                emit_terminal_event=runtime.emit_terminal_event,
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
        except _SCHEDULER_RECOVERABLE as exc:
            await _write_scheduler_dlq(
                exc,
                event_type="auto_extract_coordination_finalize_failed",
                error_code="extract.coordination_finalize_failed",
                tenant_id=tenant_id,
                graph_run_id=job.graph_run_id_wire,
                conversation_record_id=job.conversation_record_id,
                emit_terminal_event=runtime.emit_terminal_event,
            )

    runtime.schedule_background(_runner())


__all__ = [
    "AutoExtractCoordinatorProvider",
    "AutoExtractRunner",
    "AutoExtractRuntimePorts",
    "default_auto_extract_runtime_ports",
    "drain_auto_extract_background_tasks",
    "maybe_schedule_auto_extract",
]
