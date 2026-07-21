"""Controlled BrainSynapse query executor."""

from __future__ import annotations

import asyncio

from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.faults import classify_exception
from contextunity.core.types import is_object_dict

from contextunity.router.cortex.brain_reads import (
    BrainReadAuthority,
    BrainReadCoalescerFullError,
    BrainReadDeadlineExceededError,
    BrainReadExecution,
    BrainReadQueueFullError,
    SynapseRead,
    SynapseResultSet,
    depth_for_limit,
    get_brain_read_control_plane,
    request_identity,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from .client import get_brain_client as _get_brain_client
from .read_common import (
    emit_memory_injection_failed,
    execution_fields,
    record_brain_read,
    record_brain_read_failure,
    report_brain_read_outcome,
    run_constraint,
    synapse_query_cache_key,
)
from .schemas import BrainSynapseQueryConfig


async def brain_synapse_query_executor(
    state: GraphState, config: BrainSynapseQueryConfig
) -> PlatformResult:
    """Query BrainSynapses through one concrete authority-bound request."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_synapse_query")
    requested_depth = depth_for_limit(config.limit, standard=3, deep=10)
    request = SynapseRead(
        authority=BrainReadAuthority.from_token(
            token=access_token,
            tenant_id=tenant_id,
            visibility_scope="tenant",
        ),
        action_type=config.action_type,
        agent_id=config.agent_id,
        node_role=config.node_role,
        status=config.status,
        scope_path=config.scope_path,
        min_q=config.min_q,
        limit=config.limit,
        requested_depth=requested_depth,
        effective_depth=requested_depth,
        run_constraint=run_constraint(state),
    )
    plane = get_brain_read_control_plane()
    controlled = plane.bulkhead.enabled or plane.coalescer.enabled or plane.policy.enabled
    cache_allowed = not controlled or (plane.coalescer.enabled and not plane.policy.enabled)
    cache_key = (
        request_identity(request) if controlled else synapse_query_cache_key(tenant_id, config)
    )
    raw_cache = read_state_input(state, "_synapse_query_cache", default={})
    cache = raw_cache if is_object_dict(raw_cache) else {}
    cached = cache.get(cache_key) if cache_allowed else None
    if isinstance(cached, list):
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
                "synapses": cached,
                "cache_hit": True,
                "_synapse_query_cache": cache,
                **execution_fields(execution),
            }
        return {"synapses": cached, "cache_hit": True, "_synapse_query_cache": cache}

    client = _get_brain_client(tenant_id, access_token)

    async def _operation(concrete: object) -> SynapseResultSet:
        if not isinstance(concrete, SynapseRead):
            raise PlatformServiceError(
                message="Synapse query received the wrong resolved request type",
                service_name="brain",
            )
        try:
            values = await client.query_synapses(
                tenant_id=tenant_id,
                action_type=concrete.action_type,
                agent_id=concrete.agent_id,
                node_role=concrete.node_role,
                status=concrete.status,
                scope_path=concrete.scope_path,
                min_q=concrete.min_q,
                limit=concrete.limit,
            )
        except Exception as exc:
            await emit_memory_injection_failed(
                exc,
                tenant_id=tenant_id,
                component="brain_synapse_query",
            )
            raise
        return SynapseResultSet(values=tuple(values))

    try:
        result, execution = await plane.execute(request, _operation)
    except (BrainReadQueueFullError, BrainReadCoalescerFullError):
        if controlled:
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="synapse_query",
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
                query_kind="synapse_query",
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
                query_kind="synapse_query",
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
    if not isinstance(result, SynapseResultSet):
        raise PlatformServiceError(
            message="Synapse query returned the wrong result contract",
            service_name="brain",
        )
    if execution.degraded:
        fault_ref = await report_brain_read_outcome(
            tenant_id=tenant_id,
            query_kind="synapse_query",
            fault_code="brain.read.degraded",
            fault_class="infra_fault",
            state=state,
        )
        record_brain_read(execution, fault_ref=fault_ref, retryable=True)
    else:
        record_brain_read(execution)
    values = [dict(item) for item in result.values]
    payload: PlatformResult = {"synapses": values, "cache_hit": False}
    if execution.controlled:
        payload.update(execution_fields(execution))
    next_cache = {**cache, cache_key: values} if cache_allowed else cache
    return {**payload, "_synapse_query_cache": next_cache}
