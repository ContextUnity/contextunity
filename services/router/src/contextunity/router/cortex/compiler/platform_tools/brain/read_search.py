"""Controlled Brain cell-search executor."""

from __future__ import annotations

from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.faults import classify_exception
from contextunity.core.search_cells import SearchCellsResult

from contextunity.router.cortex.brain_reads import (
    BrainReadAuthority,
    BrainReadCoalescerFullError,
    BrainReadDeadlineExceededError,
    BrainReadQueueFullError,
    CellSearchRead,
    depth_for_limit,
    get_brain_read_control_plane,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState
from contextunity.router.cortex.udb_reporter import brain_search_with_udb_recovery
from contextunity.router.modules.observability.run_evidence import FaultRef

from ..helpers.base import resolve_tenant_and_token
from ..helpers.contracts import PlatformResult
from ..helpers.state import get_last_message_text
from .client import get_brain_client as _get_brain_client
from .read_common import (
    execution_fields,
    record_brain_read,
    record_brain_read_failure,
    record_brain_read_policy_fault,
    report_brain_read_outcome,
    run_constraint,
)
from .schemas import BrainSearchConfig


async def brain_search_executor(state: GraphState, config: BrainSearchConfig) -> PlatformResult:
    """Execute one concrete, authority-bound Brain cell search."""
    tenant_id, access_token = resolve_tenant_and_token(state, binding="brain_search")
    query_value = read_state_input(state, "query") or read_state_input(state, "search_query")
    query = (
        query_value
        if isinstance(query_value, str) and query_value
        else get_last_message_text(state)
    )
    if not query.strip():
        raise PlatformServiceError(
            message="Brain search requires a non-empty query",
            service_name="brain",
        )
    requested_depth = depth_for_limit(config.top_k, standard=10, deep=25)
    request = CellSearchRead(
        authority=BrainReadAuthority.from_token(
            token=access_token,
            tenant_id=tenant_id,
            visibility_scope=(f"user:{access_token.user_id}" if access_token.user_id else "tenant"),
        ),
        query_text=query,
        limit=config.top_k,
        source_types=(config.collection,) if config.collection else (),
        requested_depth=requested_depth,
        effective_depth=requested_depth,
        run_constraint=run_constraint(state),
        scope=config.to_search_scope(),
    )
    client = _get_brain_client(tenant_id, access_token)
    plane = get_brain_read_control_plane()
    controlled = plane.bulkhead.enabled or plane.coalescer.enabled or plane.policy.enabled
    search_fault_recorded = False

    async def _operation(concrete: object) -> SearchCellsResult:
        if not isinstance(concrete, CellSearchRead):
            raise PlatformServiceError(
                message="Brain search received the wrong resolved request type",
                service_name="brain",
            )

        def _on_fault(fault_ref: FaultRef) -> None:
            nonlocal search_fault_recorded
            record_brain_read_failure(
                concrete,
                outcome="brain_unavailable",
                fault_ref=fault_ref,
                retryable=True,
            )
            search_fault_recorded = True

        response = await brain_search_with_udb_recovery(
            client=client,
            tenant_id=tenant_id,
            query_text=concrete.query_text,
            limit=concrete.limit,
            source_types=list(concrete.source_types),
            trace_id=state.get("trace_id"),
            node_id=state.get("_last_node"),
            scope=concrete.scope,
            on_fault=_on_fault if controlled else None,
        )
        response.require_applied()
        return response

    try:
        result, execution = await plane.execute(request, _operation)
    except (BrainReadQueueFullError, BrainReadCoalescerFullError):
        if controlled:
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="cell_search",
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
                query_kind="cell_search",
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
    except Exception as exc:
        fault_class = classify_exception(exc)
        if fault_class == "policy_fault":
            record_brain_read_policy_fault(request)
        if (
            controlled
            and not search_fault_recorded
            and fault_class in {"infra_fault", "upstream_fault"}
        ):
            fault_ref = await report_brain_read_outcome(
                tenant_id=tenant_id,
                query_kind="cell_search",
                fault_code="brain.read.unavailable",
                fault_class=fault_class,
                state=state,
            )
            record_brain_read_failure(
                request,
                outcome="brain_unavailable",
                fault_ref=fault_ref,
                retryable=True,
            )
        raise
    if not isinstance(result, SearchCellsResult):
        raise PlatformServiceError(
            message="Brain search returned the wrong result contract",
            service_name="brain",
        )
    effective_scope = result.summary.effective_scope
    if effective_scope is None:
        raise PlatformServiceError(
            message="Applied Brain search omitted its effective scope",
            service_name="brain",
        )
    if execution.degraded:
        fault_ref = await report_brain_read_outcome(
            tenant_id=tenant_id,
            query_kind="cell_search",
            fault_code="brain.read.degraded",
            fault_class="infra_fault",
            state=state,
        )
        record_brain_read(execution, fault_ref=fault_ref, retryable=True)
    else:
        record_brain_read(execution)
    payload: PlatformResult = {
        "results": [item.model_copy(deep=True) for item in result.cells],
        "query": query,
        "top_k": config.top_k,
        "scope": effective_scope.model_dump(mode="json"),
        "search_summary": result.summary.model_dump(mode="json"),
    }
    if execution.controlled:
        payload.update(execution_fields(execution))
    return payload
