"""Controlled Brain conversation/fact read executor."""

from __future__ import annotations

import asyncio

from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.faults import classify_exception
from contextunity.core.sdk.conversation import ConversationRecord, conversation_record_to_wire
from contextunity.core.types import JsonDict, is_object_dict

from contextunity.router.cortex.brain_reads import (
    BrainReadAuthority,
    BrainReadCoalescerFullError,
    BrainReadDeadlineExceededError,
    BrainReadDepth,
    BrainReadExecution,
    BrainReadQueueFullError,
    MemoryRead,
    MemoryResultSet,
    get_brain_read_control_plane,
    request_identity,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from .client import get_brain_client as _get_brain_client
from .read_common import (
    cells_to_fact_map,
    emit_memory_injection_failed,
    execution_fields,
    memory_read_cache_key,
    record_brain_read,
    record_brain_read_failure,
    report_brain_read_outcome,
    run_constraint,
)
from .schemas import BrainMemoryReadConfig

_DEFAULT_DEPTH: BrainReadDepth = "standard"


async def brain_memory_read_executor(
    state: GraphState, config: BrainMemoryReadConfig
) -> PlatformResult:
    """Read bounded user memory through one resolved Brain-read request."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_memory_read")
    user_id = access_token.user_id
    if not user_id:
        raise SecurityError("brain_memory_read requires a user-bound token")
    if config.user_id is not None and config.user_id != user_id:
        raise SecurityError("brain_memory_read user_id override must match the access token user")
    requested_depth: BrainReadDepth = config.search_depth or _DEFAULT_DEPTH
    request = MemoryRead(
        authority=BrainReadAuthority.from_token(
            token=access_token,
            tenant_id=tenant_id,
            visibility_scope=f"user:{user_id}",
        ),
        user_id=user_id,
        include_facts=config.include_facts,
        include_conversation_history=config.include_conversation_history,
        facts_limit=config.facts_limit,
        history_limit=config.last_n,
        scope_path=config.scope_path,
        requested_depth=requested_depth,
        effective_depth=requested_depth,
        run_constraint=run_constraint(state),
    )
    plane = get_brain_read_control_plane()
    controlled = plane.bulkhead.enabled or plane.coalescer.enabled or plane.policy.enabled
    cache_allowed = not controlled or (plane.coalescer.enabled and not plane.policy.enabled)
    cache_key = (
        request_identity(request)
        if controlled
        else memory_read_cache_key(tenant_id, user_id, config)
    )
    raw_cache = read_state_input(state, "_memory_read_cache", default={})
    if not is_object_dict(raw_cache) or not raw_cache:
        memory_state = state.get("memory")
        if is_object_dict(memory_state):
            nested = memory_state.get("_memory_read_cache")
            raw_cache = nested if is_object_dict(nested) else {}
    cache = raw_cache if is_object_dict(raw_cache) else {}
    cached = cache.get(cache_key) if cache_allowed else None
    if is_object_dict(cached):
        if controlled:
            execution = BrainReadExecution(
                request=request,
                outcome="cache_hit",
                degraded=False,
                queue_wait_ms=0.0,
                duration_ms=0.0,
                controlled=True,
            )
            record_brain_read(execution)
            return {
                **cached,
                "cache_hit": True,
                "_memory_read_cache": cache,
                **execution_fields(execution),
            }
        return {**cached, "cache_hit": True, "_memory_read_cache": cache}

    client = _get_brain_client(tenant_id, access_token)

    async def _operation(concrete: object) -> MemoryResultSet:
        if not isinstance(concrete, MemoryRead):
            raise PlatformServiceError(
                message="Memory read received the wrong resolved request type",
                service_name="brain",
            )
        conversation_records: list[ConversationRecord] = []
        facts: JsonDict = {}
        try:
            if concrete.include_conversation_history:
                conversation_records = await client.query_conversation_history(
                    tenant_id=tenant_id,
                    projection="recent",
                    user_id=user_id,
                    limit=concrete.history_limit,
                )
            if concrete.include_facts:
                cells = await client.query_cells(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    limit=concrete.facts_limit,
                    scope_path=concrete.scope_path,
                )
                facts = cells_to_fact_map(cells)
        except Exception as exc:
            await emit_memory_injection_failed(
                exc,
                tenant_id=tenant_id,
                component="brain_memory_read",
            )
            raise
        return MemoryResultSet(
            conversation_records=tuple(conversation_records),
            facts=facts,
        )

    try:
        result, execution = await plane.execute(request, _operation)
    except (BrainReadQueueFullError, BrainReadCoalescerFullError):
        if controlled:
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="memory_read",
                fault_code="brain.read.queue_full",
                fault_class="infra_fault",
                state=state,
            )
            record_brain_read_failure(
                request,
                outcome="queue_full",
                fault_ref=fault_ref,
                retryable=True,
            )
        raise
    except BrainReadDeadlineExceededError:
        if controlled:
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="memory_read",
                fault_code="brain.read.deadline_exceeded",
                fault_class="infra_fault",
                state=state,
            )
            record_brain_read_failure(
                request,
                outcome="deadline_exceeded",
                fault_ref=fault_ref,
                retryable=True,
            )
        raise
    except (SecurityError, asyncio.CancelledError):
        raise
    except Exception as exc:
        if controlled:
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="memory_read",
                fault_code="brain.read.unavailable",
                fault_class=classify_exception(exc),
                state=state,
            )
            record_brain_read_failure(
                request,
                outcome="brain_unavailable",
                fault_ref=fault_ref,
                retryable=True,
            )
        raise
    if not isinstance(result, MemoryResultSet):
        raise PlatformServiceError(
            message="Memory read returned the wrong result contract",
            service_name="brain",
        )
    if execution.degraded:
        fault_ref = await report_brain_read_outcome(
            tenant_id=tenant_id,
            query_kind="memory_read",
            fault_code="brain.read.degraded",
            fault_class="infra_fault",
            state=state,
        )
        record_brain_read(execution, fault_ref=fault_ref, retryable=True)
    else:
        record_brain_read(execution)
    payload: PlatformResult = {
        "conversation_records": [
            conversation_record_to_wire(record) for record in result.conversation_records
        ],
        "facts": dict(result.facts),
        "user_id": user_id,
        "search_depth": execution.request.effective_depth,
        "scope_path": config.scope_path,
        "cache_hit": False,
    }
    if execution.controlled:
        payload.update(execution_fields(execution))
    next_cache = {**cache, cache_key: payload} if cache_allowed else cache
    return {**payload, "_memory_read_cache": next_cache}
