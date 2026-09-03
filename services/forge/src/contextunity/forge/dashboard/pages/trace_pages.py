"""Dashboard page contexts owned by trace search and detail views."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_str,
)
from contextunity.core.types import ContextUnitPayload, JsonDict, is_object_list

from contextunity.forge.dashboard.context_types import (
    TraceDetailContext,
    TracesSearchContext,
)
from contextunity.forge.dashboard.pages.page_fallback import log_page_fallback

if TYPE_CHECKING:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.forge.data.prompt_owner_client import PromptLookupResult, PromptOwnerLookup

DEFAULT_TRACE_TIME_RANGE = "30d"
TRACE_PAGE_SIZE = 200

_TRACE_RANGE_HOURS: dict[str, int] = {
    "1h": 1,
    "6h": 6,
    "24h": 24,
    "7d": 24 * 7,
    "30d": 24 * 30,
}


class TraceSearchClient(Protocol):
    """Brain client surface used exclusively by the trace-list page."""

    async def admin_search_traces(
        self,
        *,
        tenant_id: str | None = None,
        agent_id: str | None = None,
        graph_name: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
        service: str | None = None,
        hours: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> ContextUnitPayload: ...

    async def get_filter_options(self, *, tenant_id: str | None = None) -> JsonDict: ...

    async def close(self) -> None: ...


def _hours_for_time_range(time_range: str) -> int | None:
    """Map a dashboard range token to Brain's optional hours filter."""
    key = time_range.strip()
    if not key or key == "all":
        return None
    return _TRACE_RANGE_HOURS.get(key)


def _string_list(raw: object) -> list[str]:
    """Narrow an optional JSON list to nonempty display strings."""
    values: list[str] = []
    if not is_object_list(raw):
        return values
    for item in raw:
        text = as_str(item)
        if text:
            values.append(text)
    return values


def enrich_trace_for_display(trace: JsonDict) -> None:
    """Add display-only fields without changing Brain page membership."""
    agent_id = as_str(trace.get("agent_id"))
    trace["short_id"] = as_str(trace.get("id"))[:12] + "…"
    tools = as_json_dict_list(trace.get("tool_calls"))
    trace["tool_count"] = len(tools)
    milliseconds = as_int(trace.get("timing_ms"))
    if milliseconds > 30_000:
        trace["duration_class"] = "cu-badge-rose"
    elif milliseconds > 10_000:
        trace["duration_class"] = "cu-badge-amber"
    elif milliseconds > 3_000:
        trace["duration_class"] = "cu-badge-slate"
    else:
        trace["duration_class"] = "cu-badge-emerald"

    from contextunity.forge.dashboard.pages.tokens import apply_resolved_tokens_to_trace

    apply_resolved_tokens_to_trace(trace)
    token_usage = as_json_dict(trace.get("token_usage"))
    metadata = as_json_dict(trace.get("metadata"))
    if as_str(trace.get("trace_schema_version")) in {
        "contextunity.execution-trace/v1",
        "contextunity.execution-trace/v2",
        "contextunity.execution-trace/v3",
        "contextunity.execution-trace/v4",
        "contextunity.execution-trace/v5",
    }:
        cost = as_int(token_usage.get("cost_micros")) / 1_000_000
    else:
        cost = as_float(token_usage.get("total_cost"))
        if cost <= 0:
            from contextunity.forge.dashboard.pages.cost import estimate_trace_cost

            cost = estimate_trace_cost(trace)
    trace["cost_usd"] = f"{cost:.6f}"
    trace["model_key"] = as_str(metadata.get("model_key"))
    trace["platform"] = as_str(metadata.get("platform"))
    trace["iterations"] = as_int(metadata.get("iterations"))
    trace["agent_display"] = (
        agent_id.split(":")[-1].replace("_", " ").title() if ":" in agent_id else agent_id
    )
    graph_name = as_str(trace.get("graph_name"))
    trace["graph_display"] = graph_name.split(":")[-1] if ":" in graph_name else graph_name
    if milliseconds:
        from contextunity.forge.dashboard.filters import format_ms

        trace["duration_display"] = format_ms(milliseconds)
    else:
        trace["duration_display"] = "—"
    tool_names = [as_str(tool.get("tool")) for tool in tools if as_str(tool.get("tool"))]
    summary = ", ".join(tool_names[:3])
    if len(tool_names) > 3:
        summary += f" +{len(tool_names) - 3}"
    trace["tool_summary"] = summary


async def traces_search_context(
    *,
    client: TraceSearchClient | None = None,
    time_range: str = DEFAULT_TRACE_TIME_RANGE,
    tenant_id: str = "",
    agent_id: str = "",
    graph_name: str = "",
    user_id: str = "",
    session_id: str = "",
    service: str = "",
    page: int = 1,
) -> TracesSearchContext:
    """Build the Brain-filtered trace page and enrich every returned row."""
    if service:
        raise ValueError("service filter is unsupported by canonical Trace storage")
    if page < 1:
        raise ValueError("page must be at least 1")
    ctx: TracesSearchContext = {
        "active_nav": "traces",
        "traces": [],
        "total_traces": 0,
        "agent_ids": [],
        "agent_id": agent_id,
        "tenant_ids": [],
        "tenant_id": tenant_id,
        "graph_names": [],
        "graph_name": graph_name,
        "user_ids": [],
        "user_id": user_id,
        "session_id": session_id,
        "service": service,
        "time_range": time_range or DEFAULT_TRACE_TIME_RANGE,
        "page": page,
        "previous_page_url": "",
        "next_page_url": "",
    }
    try:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        owns = client is None
        brain_client: TraceSearchClient = client or BrainAdminClient()
        try:
            result = await brain_client.admin_search_traces(
                tenant_id=tenant_id or None,
                agent_id=agent_id or None,
                graph_name=graph_name or None,
                user_id=user_id or None,
                session_id=session_id or None,
                service=None,
                hours=_hours_for_time_range(ctx["time_range"]),
                limit=TRACE_PAGE_SIZE,
                offset=(page - 1) * TRACE_PAGE_SIZE,
            )
            traces = as_json_dict_list(result.get("traces"))
            for trace in traces:
                enrich_trace_for_display(trace)
            ctx["traces"] = traces
            ctx["total_traces"] = as_int(result.get("total"))
            filter_options = await brain_client.get_filter_options(tenant_id=tenant_id or None)
            ctx["agent_ids"] = _string_list(filter_options.get("agent_ids"))
            ctx["tenant_ids"] = _string_list(filter_options.get("tenant_ids"))
            ctx["graph_names"] = _string_list(filter_options.get("graph_names"))
            ctx["user_ids"] = _string_list(filter_options.get("user_ids"))
        finally:
            if owns:
                await brain_client.close()
    except Exception as exc:
        hint = log_page_fallback("traces_search_context:brain", exc)
        if hint:
            ctx["error_message"] = hint
    return ctx


async def _resolve_trace_prompt_lookups(
    trace: JsonDict | None, owner: PromptOwnerLookup
) -> dict[tuple[str, str], PromptLookupResult]:
    """Resolve system prompt evidence only through its registered owner."""
    from contextunity.forge.data.prompt_owner_client import PromptLookupResult

    results: dict[tuple[str, str], PromptLookupResult] = {}
    if trace is None:
        return results
    tenant_id = as_str(trace.get("tenant_id"))
    project_id = as_str(trace.get("project_id"))
    for evidence in as_json_dict_list(trace.get("prompt_evidence")):
        if as_str(evidence.get("role")) != "system":
            continue
        prompt_ref = as_str(evidence.get("prompt_ref"))
        prompt_version = as_str(evidence.get("prompt_version"))
        key = (prompt_ref, prompt_version)
        if key in results:
            continue
        if not all((tenant_id, project_id, prompt_ref, prompt_version)):
            results[key] = PromptLookupResult("unavailable", prompt_ref, prompt_version)
            continue
        try:
            results[key] = await owner.lookup_system_prompt(
                tenant_id=tenant_id,
                project_id=project_id,
                prompt_ref=prompt_ref,
                prompt_version=prompt_version,
            )
        except Exception:
            results[key] = PromptLookupResult("unavailable", prompt_ref, prompt_version)
    return results


async def trace_detail_context(
    trace_id: str,
    *,
    tenant_id: str = "",
    client: BrainAdminClient | None = None,
    prompt_owner: PromptOwnerLookup | None = None,
) -> TraceDetailContext:
    """Build the tenant-scoped trace detail context."""
    ctx: TraceDetailContext = {
        "active_nav": "traces",
        "trace_id": trace_id,
        "trace": None,
        "cost_usd": 0.0,
        "session_traces": [],
        "journey_steps": [],
        "related_conversation_records": [],
        "related_cells": [],
        "redis_state": {},
        "graph_info_json": "{}",
        "messages_flow_json": "[]",
    }
    try:
        from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context
        from contextunity.forge.data.brain_admin_client import BrainAdminClient
        from contextunity.forge.data.prompt_owner_client import RouterPromptOwnerClient

        owns = client is None
        brain_client = client or BrainAdminClient()
        try:
            trace = await brain_client.admin_get_trace_details(
                trace_id, tenant_id=tenant_id or None
            )
            conversations: list[JsonDict] = []
            cells: list[JsonDict] = []
            session_traces: list[JsonDict] = []
            artifacts: dict[str, JsonDict] = {}
            if trace is not None:
                trace_tenant_id = as_str(trace.get("tenant_id")) or None
                graph_run_id = as_str(trace.get("graph_run_id")) or None
                if trace_tenant_id and graph_run_id:
                    conversations = await brain_client.query_conversation_history(
                        tenant_id=trace_tenant_id,
                        projection="trace_related",
                        graph_run_id=graph_run_id,
                        limit=100,
                    )
                cells = await brain_client.get_cells(limit=10, tenant_id=trace_tenant_id)
                session_id = as_str(trace.get("session_id")) or None
                if session_id:
                    session_traces = await brain_client.get_session_traces(
                        session_id, tenant_id=trace_tenant_id
                    )
                project_id = (
                    as_str(trace.get("project_id"))
                    or as_str(as_json_dict(trace.get("metadata")).get("project_id"))
                    or None
                )
                for step in as_json_dict_list(trace.get("steps")):
                    artifact_ref = as_json_dict(step.get("artifact_ref"))
                    artifact_id = as_str(artifact_ref.get("artifact_id"))
                    if not artifact_id or artifact_id in artifacts:
                        continue
                    identity = as_json_dict(artifact_ref.get("identity"))
                    artifact_tenant = as_str(identity.get("tenant_id"))
                    artifact_project = as_str(identity.get("project_id"))
                    artifact_user = as_str(identity.get("user_id"))
                    if (
                        not trace_tenant_id
                        or not artifact_tenant
                        or not artifact_project
                        or not artifact_user
                        or artifact_tenant != trace_tenant_id
                        or (project_id is not None and artifact_project != project_id)
                    ):
                        artifacts[artifact_id] = {
                            "artifact_id": artifact_id,
                            "read_status": "unavailable",
                        }
                        continue
                    try:
                        artifacts[artifact_id] = await brain_client.get_execution_trace_artifact(
                            tenant_id=artifact_tenant,
                            project_id=artifact_project,
                            user_id=artifact_user,
                            artifact_id=artifact_id,
                        )
                    except Exception:
                        artifacts[artifact_id] = {
                            "artifact_id": artifact_id,
                            "read_status": "unavailable",
                        }
        finally:
            if owns:
                await brain_client.close()
        owned_prompt_client: RouterPromptOwnerClient | None = None
        owner = prompt_owner
        if owner is None:
            owned_prompt_client = RouterPromptOwnerClient()
            owner = owned_prompt_client
        try:
            prompt_lookups = await _resolve_trace_prompt_lookups(trace, owner)
        finally:
            if owned_prompt_client is not None:
                await owned_prompt_client.close()
        ctx = build_trace_detail_context(
            trace,
            trace_id,
            related_conversation_records=conversations,
            related_cells=cells,
            session_traces=session_traces,
            prompt_lookups=prompt_lookups,
            artifact_details=artifacts,
        )
    except Exception as exc:
        log_page_fallback("trace_detail:brain", exc)
    return ctx
