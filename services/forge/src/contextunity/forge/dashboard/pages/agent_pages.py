"""Dashboard page contexts owned by agent and hierarchy views."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from contextunity.core.narrowing import as_json_dict_list, as_str
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.context_types import (
    AgentDetailContext,
    AgentHierarchyContext,
)
from contextunity.forge.dashboard.pages.page_fallback import log_page_fallback

if TYPE_CHECKING:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.forge.store.agents import AgentStore


class HierarchyTraceClient(Protocol):
    """Authorized trace-detail boundary used by hierarchy visualization."""

    async def admin_get_trace_details(
        self, trace_id: str, *, tenant_id: str | None = None
    ) -> JsonDict | None: ...

    async def close(self) -> None: ...


async def agent_detail_context(
    pk: str,
    *,
    tenant_id: str = "",
    store: AgentStore | None = None,
    client: BrainAdminClient | None = None,
) -> AgentDetailContext:
    """Build the tenant-scoped agent detail context."""
    ctx: AgentDetailContext = {
        "active_nav": "agents",
        "agent_id": pk,
        "agent": None,
        "executions": [],
        "stats": {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "total_tokens": 0,
            "avg_duration_ms": 0,
        },
    }
    try:
        from contextunity.forge.dashboard.pages.agent_traces import (
            build_agent_executions,
            build_agent_stats,
            filter_traces_for_agent,
        )
        from contextunity.forge.data.brain_admin_client import BrainAdminClient
        from contextunity.forge.store.agents import default_store

        if store is None:
            with default_store() as owned_store:
                agent = owned_store.get(pk, tenant_id=tenant_id or None)
        else:
            agent = store.get(pk, tenant_id=tenant_id or None)
        ctx["agent"] = agent
        if agent is None:
            return ctx
        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            result = await brain_client.admin_search_traces(tenant_id=tenant_id or None, limit=200)
            traces = as_json_dict_list(result.get("traces"))
            agent_traces = filter_traces_for_agent(agent.agent_id, traces)
            ctx["executions"] = build_agent_executions(agent_traces)
            ctx["stats"] = build_agent_stats(agent, agent_traces)
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        log_page_fallback("agent_detail_context:store", exc)
    return ctx


async def agent_hierarchy_context(
    trace_id: str | None = None,
    *,
    tenant_id: str = "",
    client: HierarchyTraceClient | None = None,
) -> AgentHierarchyContext:
    """Build the tenant-scoped agent hierarchy context."""
    empty_hierarchy: JsonDict = {"roots": [], "nodes": [], "edges": []}
    ctx: AgentHierarchyContext = {
        "active_nav": "agents",
        "trace_id": trace_id,
        "tenant_id": tenant_id,
        "total_events": 0,
        "hierarchy": empty_hierarchy,
    }
    resolved = as_str(trace_id)
    if not resolved:
        return ctx
    try:
        from contextunity.forge.dashboard.pages.hierarchy import build_agent_hierarchy
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            trace = await brain_client.admin_get_trace_details(
                resolved, tenant_id=tenant_id or None
            )
            events = [trace] if trace is not None else []
            hierarchy = build_agent_hierarchy(events)
            ctx["total_events"] = len(events)
            ctx["hierarchy"] = hierarchy
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        log_page_fallback("agent_hierarchy_context:brain", exc)
    return ctx
