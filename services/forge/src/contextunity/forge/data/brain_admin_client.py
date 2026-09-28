"""Forge Brain Admin gRPC client (WS-8).

Thin async wrapper over the 5 Brain Admin RPCs introduced in WS-8.
Forwards the operator bearer from ``CU_FORGE_BOOTSTRAP_BEARER`` or the HTTP
session — Brain verifies the token signature and scopes.

Security contract (mirrors Brain interceptor):
- Admin RPCs require ``admin:read``; typed UDB reads require ``trace:read``
  (an ``admin:all`` operator token inherits both).
- ``AdminSearchTraces`` / analytics / memory-stats calls MUST supply
  ``tenant_id`` unless the session token has ``admin:all``.
- The client never interprets empty ``allowed_tenants`` as "all tenants" —
  that check is redundantly enforced here AND inside the Brain handler.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.brain_pb2_grpc import BrainServiceStub
from contextunity.core.config import get_core_config
from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.grpc_utils import create_channel
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.conversation import (
    ConversationProjection,
    ConversationRecord,
)
from contextunity.core.sdk.payload import get_json_dict
from contextunity.core.sdk.responses import MemoryLayerName
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.trace_inspection import (
    TraceTerminalStatus,
    validate_trace_terminal_status,
)
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCase, DebugCaseDetail, DebugCaseQuery

logger = get_contextunit_logger(__name__)


class BrainAdminClient:
    """Async client for Brain Admin RPCs (WS-8).

    Usage::

        async with BrainAdminClient() as client:
            tenants = await client.list_tenants()
            traces = await client.admin_search_traces(tenant_id="acme", limit=50)

    The client forwards the operator bearer on each call (from process env for
    background calls or from an explicitly authenticated HTTP request).
    """

    def __init__(self, host: str | None = None) -> None:
        """Initialize BrainAdminClient.

        Args:
            host: Optional explicit Brain gRPC address. Defaults to
                ``CU_BRAIN_GRPC_URL`` / ``brain_url`` from config.
        """
        config = get_core_config()
        self._host = host or config.brain_url or "localhost:50051"
        self._channel = create_channel(self._host, config=config)
        self._stub = BrainServiceStub(self._channel)

    # ── internal ──────────────────────────────────────────

    def _metadata(self) -> GrpcMetadata:
        """Build gRPC metadata with the operator bearer (Brain verifies)."""
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string

        bearer = resolve_operator_bearer_string()
        if not bearer:
            raise ConfigurationError(
                "Forge Brain client requires CU_FORGE_BOOTSTRAP_BEARER",
                code="CONFIGURATION_ERROR",
            )
        return (("authorization", f"Bearer {bearer}"),)

    async def _call(self, rpc_name: str, payload: ContextUnitPayload) -> ContextUnitPayload:
        """Dispatch a unary Brain Admin RPC and return the response payload."""
        from contextunity.core import contextunit_pb2

        unit = ContextUnit(
            payload=payload,
            provenance=[f"sdk:brain_admin_client:{rpc_name.lower()}"],
        )
        req = unit.to_protobuf(contextunit_pb2)
        rpc = getattr(self._stub, rpc_name)

        with wrap_client_error("BrainAdmin", rpc_name):
            response_pb = await rpc(req, metadata=self._metadata())

        return ContextUnit.from_protobuf(response_pb).payload

    async def _stream(self, rpc_name: str, payload: ContextUnitPayload) -> list[ContextUnitPayload]:
        """Dispatch one bounded streaming Brain RPC with operator authority."""
        from contextunity.core import contextunit_pb2

        unit = ContextUnit(
            payload=payload,
            provenance=[f"sdk:brain_admin_client:{rpc_name.lower()}"],
        )
        rpc = getattr(self._stub, rpc_name)
        responses: list[ContextUnitPayload] = []
        with wrap_client_error("BrainAdmin", rpc_name):
            async for response_pb in rpc(
                unit.to_protobuf(contextunit_pb2), metadata=self._metadata()
            ):
                responses.append(ContextUnit.from_protobuf(response_pb).payload)
        return responses

    # ── Public API ────────────────────────────────────────

    async def list_tenants(self) -> list[JsonDict]:
        """List tenants the caller may administer.

        Returns:
            List of ``{id, trace_count}`` dicts.
        """
        result = await self._call("ListTenants", {})
        return as_json_dict_list(result.get("tenants"))

    async def admin_search_traces(
        self,
        *,
        tenant_id: str | None = None,
        service: str | None = None,
        agent_id: str | None = None,
        graph_name: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
        status: TraceTerminalStatus | str | None = None,
        hours: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> ContextUnitPayload:
        """Cross-tenant trace search with only storage-backed filters.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            service: Rejected; canonical Trace storage has no service column.
            agent_id: Optional agent filter.
            graph_name: Optional graph identity filter.
            user_id: Optional trace-owner identity filter.
            session_id: Optional session identity filter.
            status: Optional status filter.
            hours: Optional time window (hours back from now).
            limit: Max results (1–1000, default 100).
            offset: Pagination offset.

        Returns:
            ``{"traces": [...], "total": int}``
        """
        if service is not None:
            raise ValueError("service filter is unsupported by canonical Trace storage")
        payload: ContextUnitPayload = {"limit": limit, "offset": offset}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if agent_id is not None:
            payload["agent_id"] = agent_id
        if graph_name is not None:
            payload["graph_name"] = graph_name
        if user_id is not None:
            payload["user_id"] = user_id
        if session_id is not None:
            payload["session_id"] = session_id
        if status is not None:
            payload["status"] = validate_trace_terminal_status(status)
        if hours is not None:
            payload["hours"] = hours
        return await self._call("AdminSearchTraces", payload)

    async def admin_get_trace_details(
        self, trace_id: str, *, tenant_id: str | None = None
    ) -> JsonDict | None:
        """Get trace details by ID, optionally constrained to a tenant.

        Restricted admin tokens must provide a tenant scope; ``None`` is reserved
        for admin:all callers and is enforced by Brain.
        """
        payload: ContextUnitPayload = {"trace_id": trace_id}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        result = await self._call("AdminGetTraceDetails", payload)
        trace = as_json_dict(result.get("trace"))
        return trace or None

    async def admin_get_system_analytics(
        self,
        *,
        tenant_id: str | None = None,
        hours: int | None = None,
    ) -> JsonDict:
        """Cross-tenant system analytics aggregates.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            hours: Optional time window (hours back from now).

        Returns:
            ``{"analytics": {...}}``
        """
        payload: ContextUnitPayload = {}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if hours is not None:
            payload["hours"] = hours
        result = await self._call("AdminGetSystemAnalytics", payload)
        return as_json_dict(result.get("analytics"))

    async def admin_get_memory_layer_stats(
        self,
        *,
        tenant_id: str | None = None,
        layer: MemoryLayerName | None = None,
    ) -> JsonDict:
        """Cross-tenant memory layer stats.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            layer: Optional layer filter (``"conversation_records"`` or ``"cells"``).

        Returns:
            ``{"layer_stats": {...}}``
        """
        payload: ContextUnitPayload = {}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if layer is not None:
            payload["layer"] = layer
        result = await self._call("AdminGetMemoryLayerStats", payload)
        return as_json_dict(result.get("layer_stats"))

    async def get_filter_options(
        self,
        *,
        tenant_id: str | None = None,
    ) -> JsonDict:
        """Distinct filter values from execution traces (for admin UI dropdowns).

        Args:
            tenant_id: Required unless session token has ``admin:all``.

        Returns:
            ``{"agent_ids": [...], "tenant_ids": [...], "graph_names": [...], "user_ids": [...]}``
        """
        payload: ContextUnitPayload = {}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        result = await self._call("AdminGetFilterOptions", payload)
        return as_json_dict(result.get("filter_options"))

    async def get_session_traces(
        self,
        session_id: str,
        *,
        tenant_id: str | None = None,
    ) -> list[JsonDict]:
        """Fetch all traces for a given session_id (cross-tenant, admin-only).

        Args:
            session_id: Session to look up.
            tenant_id: Required unless session token has ``admin:all``.

        Returns:
            List of trace dicts.
        """
        payload: ContextUnitPayload = {"session_id": session_id}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        result = await self._call("AdminGetSessionTraces", payload)
        return as_json_dict_list(result.get("traces"))

    async def get_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
    ) -> JsonDict:
        """Read one tenant/project/user-scoped protected artifact through Brain RPC."""
        result = await self._call(
            "GetExecutionTraceArtifact",
            {
                "tenant_id": tenant_id,
                "project_id": project_id,
                "user_id": user_id,
                "artifact_id": artifact_id,
            },
        )
        return as_json_dict(result)

    async def query_conversation_history(
        self,
        *,
        tenant_id: str,
        projection: ConversationProjection,
        user_id: str | None = None,
        session_id: str | None = None,
        graph_run_id: str | None = None,
        older_than_days: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[JsonDict]:
        """Read one exact tenant-bound canonical Conversation History projection."""
        payload: ContextUnitPayload = {
            "tenant_id": tenant_id,
            "projection": projection,
            "limit": limit,
            "offset": offset,
        }
        if user_id is not None:
            payload["user_id"] = user_id
        if session_id is not None:
            payload["session_id"] = session_id
        if graph_run_id is not None:
            payload["graph_run_id"] = graph_run_id
        if older_than_days is not None:
            payload["older_than_days"] = older_than_days
        records = await self._stream("QueryConversationHistory", payload)
        return [
            ConversationRecord.model_validate(record).model_dump(mode="json") for record in records
        ]

    async def get_cells(
        self,
        *,
        tenant_id: str | None = None,
        kind: str | None = None,
        limit: int = 50,
    ) -> list[JsonDict]:
        """List cells with optional tenant/kind filter (cross-tenant).

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            kind: Optional cell_kind filter.
            limit: Max results (1–500, default 50).

        Returns:
            List of cell dicts.
        """
        payload: ContextUnitPayload = {"limit": limit}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if kind is not None:
            payload["kind"] = kind
        result = await self._call("AdminGetCells", payload)
        return as_json_dict_list(result.get("nodes"))

    async def get_analytics_summary(
        self,
        *,
        tenant_id: str | None = None,
        hours: int | None = None,
    ) -> JsonDict:
        """Rich analytics summary with per-hour breakdown, token costs, tool usage.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            hours: Optional time window (hours back from now).

        Returns:
            Analytics dict with keys: total_traces, traces_24h, traces_1h,
            avg_timing_ms, p95_timing_ms, total_input_tokens, total_output_tokens,
            total_tokens, tokens_24h_in, tokens_24h_out, tokens_24h_total,
            unique_sessions, unique_users, tool_usage, traces_per_hour,
            security_event_count, total_cost, cost_24h_total.
        """
        payload: ContextUnitPayload = {}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if hours is not None:
            payload["hours"] = hours
        result = await self._call("AdminGetAnalyticsSummary", payload)
        return as_json_dict(result.get("analytics"))

    # ── Lifecycle ─────────────────────────────────────────

    async def get_debug_case(self, *, tenant_id: str, case_id: str) -> DebugCase:
        """Read one explicit tenant-scoped UDB case through Brain's typed RPC."""
        payload = await self._call(
            "GetDebugCase",
            {"tenant_id": tenant_id, "case_id": case_id},
        )
        return DebugCase.model_validate(get_json_dict(payload, "case"))

    async def get_debug_case_detail(
        self,
        *,
        tenant_id: str,
        case_id: str,
        history_limit: int = 20,
    ) -> DebugCaseDetail:
        """Read bounded raw-content-free history for one explicit tenant case."""
        payload = await self._call(
            "GetDebugCase",
            {
                "tenant_id": tenant_id,
                "case_id": case_id,
                "include_history": True,
                "history_limit": history_limit,
            },
        )
        return DebugCaseDetail.model_validate(get_json_dict(payload, "detail"))

    async def query_debug_cases(
        self,
        *,
        tenant_id: str,
        query: DebugCaseQuery,
    ) -> list[DebugCase]:
        """Return bounded tenant-scoped DebugCases through Brain streaming RPC."""
        responses = await self._stream(
            "QueryDebugCases",
            {"tenant_id": tenant_id, "query": query.model_dump(mode="json")},
        )
        return [DebugCase.model_validate(get_json_dict(payload, "case")) for payload in responses]

    async def query_recurring_faults(
        self,
        *,
        tenant_id: str,
        query: DebugCaseQuery,
    ) -> list[DebugCase]:
        """Return bounded recurring tenant faults through Brain authority."""
        responses = await self._stream(
            "QueryRecurringFaults",
            {"tenant_id": tenant_id, "query": query.model_dump(mode="json")},
        )
        return [DebugCase.model_validate(get_json_dict(payload, "case")) for payload in responses]

    async def close(self) -> None:
        """Close the underlying gRPC channel."""
        await self._channel.close()

    async def __aenter__(self) -> BrainAdminClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()


__all__ = ["BrainAdminClient"]
