"""Stable dashboard builder imports plus overview and memory page owners."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from contextunity.core.narrowing import as_float, as_int, as_json_dict, as_json_dict_list, as_str

from contextunity.forge.dashboard.context_types import (
    AgentsListContext,
    ChartDataPayload,
    IndexContext,
    MemoryStatsContext,
)
from contextunity.forge.dashboard.pages.agent_pages import (
    agent_detail_context,
    agent_hierarchy_context,
)
from contextunity.forge.dashboard.pages.page_fallback import log_page_fallback
from contextunity.forge.dashboard.pages.trace_pages import (
    DEFAULT_TRACE_TIME_RANGE,
    TRACE_PAGE_SIZE,
    trace_detail_context,
    traces_search_context,
)

__all__ = [
    "DEFAULT_TRACE_TIME_RANGE",
    "TRACE_PAGE_SIZE",
    "agent_detail_context",
    "agent_hierarchy_context",
    "agents_list_context",
    "chart_data_payload",
    "index_context",
    "memory_stats_context",
    "trace_detail_context",
    "traces_search_context",
]

if TYPE_CHECKING:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.forge.store.agents import AgentStore


async def index_context(
    *,
    tenant_id: str = "",
    client: BrainAdminClient | None = None,
    store: AgentStore | None = None,
) -> IndexContext:
    """Build the dashboard overview context."""
    ctx: IndexContext = {
        "title": "Forge",
        "active_nav": "index",
        "is_local_mode": False,
        "tenant_id": tenant_id,
        "total_agents": 0,
        "active_agents": 0,
        "total_traces": 0,
        "traces_24h": 0,
        "traces_1h": 0,
        "total_conversation_records": 0,
        "total_cells": 0,
        "tokens_24h_total": 0,
        "total_tokens": 0,
        "avg_timing_ms": 0,
        "p95_timing_ms": 0,
        "total_cost": "0.0000",
        "cost_24h_total": "0.0000",
        "unique_sessions": 0,
        "unique_users": 0,
        "security_event_count": 0,
        "traces_per_hour_json": "[]",
        "trace_by_agent": {},
        "tool_usage": {},
        "knowledge_by_kind": {},
        "services_state": {},
        "trace_by_graph": {},
    }
    try:
        from contextunity.forge.store.agents import default_store

        if store is None:
            with default_store() as owned_store:
                ctx["total_agents"] = owned_store.count(tenant_id=tenant_id or None)
                ctx["active_agents"] = owned_store.count(
                    tenant_id=tenant_id or None, status="active"
                )
        else:
            ctx["total_agents"] = store.count(tenant_id=tenant_id or None)
            ctx["active_agents"] = store.count(tenant_id=tenant_id or None, status="active")
    except Exception as exc:
        log_page_fallback("index_context:store", exc)
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            analytics = await brain_client.get_analytics_summary(tenant_id=tenant_id or None)
            ctx["total_traces"] = as_int(analytics.get("total_traces"))
            ctx["traces_24h"] = as_int(analytics.get("traces_24h"))
            ctx["traces_1h"] = as_int(analytics.get("traces_1h"))
            ctx["avg_timing_ms"] = as_int(analytics.get("avg_timing_ms"))
            ctx["p95_timing_ms"] = as_int(analytics.get("p95_timing_ms"))
            ctx["total_tokens"] = as_int(analytics.get("total_tokens"))
            ctx["tokens_24h_total"] = as_int(analytics.get("tokens_24h_total"))
            ctx["unique_sessions"] = as_int(analytics.get("unique_sessions"))
            ctx["unique_users"] = as_int(analytics.get("unique_users"))
            ctx["security_event_count"] = as_int(analytics.get("security_event_count"))
            ctx["total_cost"] = f"{as_float(analytics.get('total_cost')):.4f}"
            ctx["cost_24h_total"] = f"{as_float(analytics.get('cost_24h_total')):.4f}"
            ctx["tool_usage"] = {
                key: as_int(value)
                for key, value in as_json_dict(analytics.get("tool_usage")).items()
            }
            ctx["traces_per_hour_json"] = json.dumps(
                analytics.get("traces_per_hour") or [], ensure_ascii=False
            )
            memory = await brain_client.admin_get_memory_layer_stats(tenant_id=tenant_id or None)
            ctx["total_conversation_records"] = as_int(
                as_json_dict(memory.get("conversation_records")).get("count")
            )
            ctx["total_cells"] = as_int(as_json_dict(memory.get("cells")).get("count"))
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        log_page_fallback("index_context:brain", exc)
    return ctx


async def agents_list_context(
    *, tenant_id: str = "", store: AgentStore | None = None
) -> AgentsListContext:
    """Build the tenant-scoped agent list context."""
    ctx: AgentsListContext = {
        "active_nav": "agents",
        "agents": [],
        "tenants": [],
        "tenant_filter": tenant_id,
        "status_filter": "",
    }
    try:
        from contextunity.forge.store.agents import default_store

        if store is None:
            with default_store() as owned_store:
                ctx["agents"] = owned_store.list(tenant_id=tenant_id or None)
                ctx["tenants"] = owned_store.tenants(tenant_id=tenant_id or None)
        else:
            ctx["agents"] = store.list(tenant_id=tenant_id or None)
            ctx["tenants"] = store.tenants(tenant_id=tenant_id or None)
    except Exception as exc:
        log_page_fallback("agents_list_context:store", exc)
    return ctx


async def memory_stats_context(
    *, tenant_id: str = "", client: BrainAdminClient | None = None
) -> MemoryStatsContext:
    """Build the memory statistics page context."""
    ctx: MemoryStatsContext = {
        "active_nav": "memory",
        "tenant_id": tenant_id,
        "layer": "",
        "time_range": "24h",
        "layer_stats": {},
        "cells": [],
        "knowledge_stats": {"total": 0},
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            memory = await brain_client.admin_get_memory_layer_stats(tenant_id=tenant_id or None)
            ctx["cells"] = await brain_client.get_cells(tenant_id=tenant_id or None, limit=50)
            cells_stats = as_json_dict(memory.get("cells"))
            ctx["layer_stats"] = {
                "conversation_history": {
                    "total_items": as_int(
                        as_json_dict(memory.get("conversation_records")).get("count")
                    )
                },
                "knowledge": {
                    "total_items": as_int(cells_stats.get("count")),
                    "by_source_type": as_json_dict(cells_stats.get("by_source_type")),
                },
            }
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        log_page_fallback("memory_stats_context:brain", exc)
    return ctx


async def chart_data_payload(
    *, tenant_id: str = "", client: BrainAdminClient | None = None
) -> ChartDataPayload:
    """Build chart-series data from Brain analytics."""
    payload: ChartDataPayload = {"labels": [], "completed": [], "failed": [], "running": []}
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            analytics = await brain_client.get_analytics_summary(tenant_id=tenant_id or None)
            for item in as_json_dict_list(analytics.get("traces_per_hour")):
                payload["labels"].append(as_str(item.get("hour")))
                count = as_int(item.get("count"))
                payload["completed"].append(count)
                payload["failed"].append(0)
                payload["running"].append(0)
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        log_page_fallback("chart_data_payload:brain", exc)
    return payload
