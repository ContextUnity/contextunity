"""Forge Brain Admin gRPC client (WS-8).

Thin async wrapper over the 5 Brain Admin RPCs introduced in WS-8.
Acquires the ``admin:read`` session token via
``get_forge_session().get_admin_token()`` — never via ``mint_service_token``.

Security contract (mirrors Brain interceptor):
- All calls require ``admin:read`` (enforced by Brain's interceptor).
- ``AdminSearchTraces`` / analytics / memory-stats calls MUST supply
  ``tenant_id`` unless the session token has ``admin:all``.
- The client never interprets empty ``allowed_tenants`` as "all tenants" —
  that check is redundantly enforced here AND inside the Brain handler.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.brain_pb2_grpc import BrainServiceStub
from contextunity.core.config import get_core_config
from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.grpc_utils import create_channel
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.types import ContextUnitPayload, JsonDict

logger = get_contextunit_logger(__name__)

if TYPE_CHECKING:
    from contextunity.core.tokens import ContextToken

# ── Type alias for clarity ──────────────────────────────


def _get_admin_token() -> ContextToken:
    """Resolve admin:read token — Shield session first, else HMAC (CU_PROJECT_SECRET)."""
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.forge.auth.hmac_identity import resolve_dashboard_hmac_token
    from contextunity.forge.auth.session import get_forge_session
    from contextunity.forge.config import get_config

    try:
        return get_forge_session().get_admin_token()
    except ConfigurationError:
        token = resolve_dashboard_hmac_token(get_config())
        if token is None:
            raise ConfigurationError(
                "Forge Brain client requires Shield session or CU_PROJECT_SECRET (HMAC mode)",
                code="CONFIGURATION_ERROR",
            ) from None
        return token


class BrainAdminClient:
    """Async client for Brain Admin RPCs (WS-8).

    Usage::

        async with BrainAdminClient() as client:
            tenants = await client.list_tenants()
            traces = await client.admin_search_traces(tenant_id="nszu", limit=50)

    The client acquires the ``admin:read`` token from the process-wide
    ``ForgeSession`` on each call (the session caches the token and only
    re-verifies when expired).
    """

    def __init__(self, host: str | None = None) -> None:
        """Initialize BrainAdminClient.

        Args:
            host: Optional explicit Brain gRPC address. Defaults to
                ``CU_BRAIN_GRPC_URL`` / ``brain_url`` from config.
        """
        config = get_core_config()
        self._host = host or config.brain_url or "localhost:50051"
        self._channel = create_channel(self._host)
        self._stub = BrainServiceStub(self._channel)

    # ── internal ──────────────────────────────────────────

    def _metadata(self) -> GrpcMetadata:
        """Build gRPC metadata bearing the signed admin:read token."""
        from contextunity.core import create_grpc_metadata_with_token
        from contextunity.core.signing import get_signing_backend

        token = _get_admin_token()
        backend = get_signing_backend()
        return create_grpc_metadata_with_token(token, backend=backend)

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
        status: str | None = None,
        hours: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> ContextUnitPayload:
        """Cross-tenant trace search.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            service: Optional service filter.
            agent_id: Optional agent filter.
            status: Optional status filter.
            hours: Optional time window (hours back from now).
            limit: Max results (1–1000, default 100).
            offset: Pagination offset.

        Returns:
            ``{"traces": [...], "total": int}``
        """
        payload: ContextUnitPayload = {"limit": limit, "offset": offset}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if service is not None:
            payload["service"] = service
        if agent_id is not None:
            payload["agent_id"] = agent_id
        if status is not None:
            payload["status"] = status
        if hours is not None:
            payload["hours"] = hours
        return await self._call("AdminSearchTraces", payload)

    async def admin_get_trace_details(self, trace_id: str) -> JsonDict | None:
        """Get full trace details by ID (cross-tenant).

        Returns:
            Trace dict or ``None`` if not found.
        """
        result = await self._call("AdminGetTraceDetails", {"trace_id": trace_id})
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
        layer: str | None = None,
    ) -> JsonDict:
        """Cross-tenant memory layer stats.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            layer: Optional layer filter (``"episodes"`` or ``"knowledge_nodes"``).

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
        """Distinct filter values from agent_traces (for admin UI dropdowns).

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

    async def get_related_episodes(self, trace_id: str) -> list[JsonDict]:
        """Fetch episodic_events related to a trace by trace_id (cross-tenant).

        Args:
            trace_id: Trace to look up related episodes for.

        Returns:
            List of episode dicts (empty if trace not found or access denied).
        """
        result = await self._call("AdminGetRelatedEpisodes", {"trace_id": trace_id})
        return as_json_dict_list(result.get("episodes"))

    async def search_episodes(
        self,
        *,
        tenant_id: str | None = None,
        user_id: str | None = None,
        session_id: str | None = None,
        hours: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> ContextUnitPayload:
        """Cross-tenant episodic event search with pagination.

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            user_id: Optional user filter.
            session_id: Optional session filter.
            hours: Optional time window (hours back from now).
            limit: Max results (1–1000, default 100).
            offset: Pagination offset.

        Returns:
            ``{"events": [...], "total": int}``
        """
        payload: ContextUnitPayload = {"limit": limit, "offset": offset}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if user_id is not None:
            payload["user_id"] = user_id
        if session_id is not None:
            payload["session_id"] = session_id
        if hours is not None:
            payload["hours"] = hours
        return await self._call("AdminSearchEpisodes", payload)

    async def get_knowledge_nodes(
        self,
        *,
        tenant_id: str | None = None,
        kind: str | None = None,
        limit: int = 50,
    ) -> list[JsonDict]:
        """List knowledge_nodes with optional tenant/kind filter (cross-tenant).

        Args:
            tenant_id: Required unless session token has ``admin:all``.
            kind: Optional node_kind filter.
            limit: Max results (1–500, default 50).

        Returns:
            List of node dicts.
        """
        payload: ContextUnitPayload = {"limit": limit}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if kind is not None:
            payload["kind"] = kind
        result = await self._call("AdminGetKnowledgeNodes", payload)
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

    async def close(self) -> None:
        """Close the underlying gRPC channel."""
        await self._channel.close()

    async def __aenter__(self) -> BrainAdminClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()


__all__ = ["BrainAdminClient"]
