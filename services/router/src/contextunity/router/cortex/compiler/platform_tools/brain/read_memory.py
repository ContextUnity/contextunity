"""Controlled Brain conversation/fact read executor."""

from __future__ import annotations

import asyncio

from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.faults import classify_exception
from contextunity.core.sdk.conversation import ConversationRecord, conversation_record_to_wire
from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire
from contextunity.core.search_cells import SearchCellsGateOffError, SearchScope
from contextunity.core.types import JsonDict, is_object_dict

from contextunity.router.core.config import get_core_config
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
from ..helpers.state import get_last_message_text
from .client import BrainClientProtocol
from .client import get_brain_client as _get_brain_client
from .graph_first import retrieve_graph_first_memory
from .graph_first_runtime import (
    record_graph_first_execution,
    record_graph_first_failure,
    record_graph_first_gate_off,
)
from .read_common import (
    cells_to_fact_map,
    emit_memory_injection_failed,
    execution_fields,
    record_brain_read,
    record_brain_read_failure,
    record_graph_first_read,
    report_brain_read_outcome,
    run_constraint,
)
from .schemas import BrainMemoryReadConfig
from .transport_pool import get_brain_transport_pool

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
    query = ""
    for query_value in (
        read_state_input(state, "query"),
        read_state_input(state, "search_query"),
        get_last_message_text(state),
    ):
        if isinstance(query_value, str) and query_value.strip():
            query = query_value.strip()
            break
    if not query:
        raise PlatformServiceError(
            message="Brain memory read requires a non-empty query",
            service_name="brain",
        )
    scope = (
        SearchScope(mode="tenant")
        if config.scope_path is None
        else SearchScope(mode="exact", path=config.scope_path)
    )
    graph_first_settings = get_core_config().memory.graph_first_retrieval
    graph_first_enabled = graph_first_settings.enabled and config.include_facts
    request = MemoryRead(
        authority=BrainReadAuthority.from_token(
            token=access_token,
            tenant_id=tenant_id,
            visibility_scope=f"user:{user_id}",
        ),
        user_id=user_id,
        query_text=query,
        include_facts=config.include_facts,
        include_conversation_history=config.include_conversation_history,
        facts_limit=config.facts_limit,
        history_limit=config.last_n,
        scope_path=config.scope_path,
        scope=scope,
        requested_depth=requested_depth,
        effective_depth=requested_depth,
        run_constraint=run_constraint(state),
        graph_first_cache_key=(
            graph_first_settings.model_dump_json() if graph_first_enabled else "disabled"
        ),
    )
    plane = get_brain_read_control_plane()
    controlled = plane.bulkhead.enabled or plane.coalescer.enabled or plane.policy.enabled
    cache_allowed = not controlled or (plane.coalescer.enabled and not plane.policy.enabled)
    # State carries this cache per run; the key retains the full authority,
    # run constraint, canonical query, and exact/tenant scope for isolation.
    cache_key = request_identity(request)
    raw_cache = read_state_input(state, "_memory_read_cache", default={})
    if not is_object_dict(raw_cache) or not raw_cache:
        memory_state = state.get("memory")
        if is_object_dict(memory_state):
            nested = memory_state.get("_memory_read_cache")
            raw_cache = nested if is_object_dict(nested) else {}
    cache = raw_cache if is_object_dict(raw_cache) else {}
    cached = cache.get(cache_key) if cache_allowed else None
    cached_explanation: GraphFirstRetrievalExplanationWire | None = None
    if graph_first_enabled and is_object_dict(cached):
        raw_explanation = cached.get("_graph_first_retrieval_explanation")
        if is_object_dict(raw_explanation):
            try:
                cached_explanation = GraphFirstRetrievalExplanationWire.model_validate(
                    raw_explanation
                )
            except ValueError:
                cached = None
        else:
            cached = None
    if is_object_dict(cached):
        if graph_first_enabled and cached_explanation is not None:
            cache_execution = BrainReadExecution(
                request=request,
                outcome="cache_hit",
                degraded=False,
                queue_wait_ms=0.0,
                duration_ms=0.0,
                controlled=controlled,
            )
            record_graph_first_read(
                request,
                outcome="cache_hit",
                degraded=False,
                queue_wait_ms=0,
                duration_ms=0,
                retryable=False,
                explanation=cached_explanation,
            )
            response: PlatformResult = {
                **cached,
                "cache_hit": True,
                "_memory_read_cache": cache,
            }
            if controlled:
                response.update(execution_fields(cache_execution))
            return response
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

    client: BrainClientProtocol | None = None

    async def _operation(concrete: object) -> MemoryResultSet:
        if client is None:
            raise PlatformServiceError(
                message="Memory read started without a Brain client lease",
                service_name="brain",
            )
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
                if graph_first_enabled:
                    graph_first = await retrieve_graph_first_memory(
                        client,
                        tenant_id=tenant_id,
                        query_text=concrete.query_text,
                        scope=concrete.scope,
                        settings=graph_first_settings,
                        facts_limit=concrete.facts_limit,
                    )
                    return MemoryResultSet(
                        conversation_records=tuple(conversation_records),
                        facts=graph_first.raw_facts,
                        engram_markdown=graph_first.markdown,
                        graph_first_explanation=graph_first.explanation,
                    )
                search_result = await client.search_cells(
                    tenant_id=tenant_id,
                    query_text=concrete.query_text,
                    scope=concrete.scope,
                    limit=concrete.facts_limit,
                )
                cells = search_result.require_applied()
                facts = cells_to_fact_map([cell.model_dump(mode="json") for cell in cells])
        except SearchCellsGateOffError:
            raise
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
        pool = get_brain_transport_pool()
        if pool is None:
            client = _get_brain_client(tenant_id, access_token)
            result, execution = await plane.execute(request, _operation)
        else:
            async with pool.acquire(tenant_id, access_token) as client:
                result, execution = await plane.execute(request, _operation)
    except (BrainReadQueueFullError, BrainReadCoalescerFullError):
        if graph_first_enabled:
            await record_graph_first_failure(
                request=request,
                state=state,
                tenant_id=tenant_id,
                fault_code="brain.read.queue_full",
                fault_class="infra_fault",
                outcome="queue_full",
            )
        elif controlled:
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
        if graph_first_enabled:
            await record_graph_first_failure(
                request=request,
                state=state,
                tenant_id=tenant_id,
                fault_code="brain.read.deadline_exceeded",
                fault_class="infra_fault",
                outcome="deadline_exceeded",
            )
        elif controlled:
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
    except SearchCellsGateOffError:
        if graph_first_enabled:
            record_graph_first_gate_off(request)
        raise
    except (SecurityError, asyncio.CancelledError):
        raise
    except Exception as exc:
        if graph_first_enabled:
            await record_graph_first_failure(
                request=request,
                state=state,
                tenant_id=tenant_id,
                fault_code="brain.read.unavailable",
                fault_class=classify_exception(exc),
                outcome="brain_unavailable",
            )
        elif controlled:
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
    if graph_first_enabled:
        explanation = result.graph_first_explanation
        if explanation is None:
            raise PlatformServiceError(
                message="Graph-first memory read omitted its retrieval explanation",
                service_name="brain",
            )
        await record_graph_first_execution(
            request=request,
            execution=execution,
            explanation=explanation,
            state=state,
            tenant_id=tenant_id,
        )
    elif execution.degraded:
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
    if result.engram_markdown:
        payload["engram_markdown"] = list(result.engram_markdown)
    if graph_first_enabled and result.graph_first_explanation is not None:
        payload["_graph_first_retrieval_explanation"] = {
            "outcome": result.graph_first_explanation.outcome,
            "source": result.graph_first_explanation.source,
            "fallback": result.graph_first_explanation.fallback,
            "matched_ref_count": result.graph_first_explanation.matched_ref_count,
        }
    if execution.controlled:
        payload.update(execution_fields(execution))
    next_cache = {**cache, cache_key: payload} if cache_allowed else cache
    return {**payload, "_memory_read_cache": next_cache}
