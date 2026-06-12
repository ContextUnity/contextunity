"""Admin handler mixin — cross-tenant observability RPCs (WS-8).

Replaces View ``brain_db`` RLS bypass (security finding S8).
All 11 RPCs require ``admin:read``.

Tenant scoping rules (enforced here — NEVER in the proto/interceptor alone):
- Token with ``admin:all``: may omit ``tenant_id`` → queries all tenants.
- Token without ``admin:all``: MUST supply a ``tenant_id`` that is in
  ``token.allowed_tenants``.  Empty ``allowed_tenants`` is NEVER
  interpreted as "all tenants" — the call fails with PERMISSION_DENIED.

All DB access goes through Brain's internal admin connection:
``self.storage.tenant_connection('*', user_id='*')``, which sets
``app.current_tenant = '*'`` transaction-locally (Brain's own RLS bypass —
never exported over the wire).
"""

from __future__ import annotations

from typing import Any

import grpc
from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.permissions import Permissions

from contextunity.brain.storage.postgres.store.helpers import fetch_all as _fetch_all_typed

from ...payloads import (
    AdminGetAnalyticsSummaryPayload,
    AdminGetFilterOptionsPayload,
    AdminGetKnowledgeNodesPayload,
    AdminGetMemoryLayerStatsPayload,
    AdminGetRelatedEpisodesPayload,
    AdminGetSessionTracesPayload,
    AdminGetSystemAnalyticsPayload,
    AdminGetTraceDetailsPayload,
    AdminSearchEpisodesPayload,
    AdminSearchTracesPayload,
    ListTenantsPayload,
)
from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    validate_token_for_read,
)

logger = get_contextunit_logger(__name__)


async def _fetch_all(conn: Any, query: str, params: Any) -> list[Any]:
    """Thin wrapper so row values are typed Any — avoids false-positive JsonValue-union errors
    when callers cast DB columns to int/float/datetime."""
    return await _fetch_all_typed(conn, query, params)


def _require_admin_tenant_scope(token: object, tenant_id: str | None, rpc_name: str) -> str | None:
    """Enforce tenant scoping for admin RPCs.

    Returns the resolved tenant_id (or None = all tenants, only when admin:all).

    Rules:
    - ``admin:all`` → tenant_id optional; None means query all tenants.
    - No ``admin:all`` → tenant_id REQUIRED and must be in allowed_tenants.
    - Empty allowed_tenants without admin:all → always PERMISSION_DENIED.

    Raises:
        SecurityError: if the scoping contract is violated.
    """
    from contextunity.core.tokens import ContextToken

    if not isinstance(token, ContextToken):
        raise SecurityError(message="Missing ContextToken for admin RPC")

    has_admin_all = token.has_permission(Permissions.ADMIN_ALL)

    if has_admin_all:
        # admin:all: tenant_id is optional; if supplied, validate it
        if tenant_id:
            # Even admin:all callers may supply tenant_id for filtering
            return tenant_id
        return None  # None → query all tenants

    # No admin:all: tenant_id is REQUIRED
    if not tenant_id:
        raise SecurityError(
            message=(
                f"{rpc_name}: tenant_id is required when token does not have admin:all. "
                "Empty allowed_tenants is never treated as cross-tenant access."
            )
        )

    # Validate the supplied tenant_id is in the token's allowed_tenants
    if not token.can_access_tenant(tenant_id):
        raise SecurityError(
            message=(
                f"{rpc_name}: tenant access denied for tenant_id={tenant_id!r}. "
                f"Token allowed_tenants={list(token.allowed_tenants)!r}"
            )
        )

    return tenant_id


def _token_can_view_tenant(token: object, tenant_id: str) -> bool:
    """Whether an admin token may view a resource that belongs to ``tenant_id``.

    Used for by-id lookups where the resource's tenant is only known after the
    fetch (e.g. ``AdminGetTraceDetails``).

    - ``admin:all`` → any tenant.
    - otherwise the tenant must be in ``allowed_tenants``; empty
      ``allowed_tenants`` without ``admin:all`` → never.
    """
    from contextunity.core.tokens import ContextToken

    if not isinstance(token, ContextToken):
        return False
    if token.has_permission(Permissions.ADMIN_ALL):
        return True
    return bool(tenant_id) and token.can_access_tenant(tenant_id)


class AdminHandlersMixin(BrainHandlerBase):
    """Mixin for Brain Admin cross-tenant observability RPCs (WS-8)."""

    @grpc_error_handler
    async def ListTenants(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """List tenants the caller may administer.

        admin:all → all tenants in the DB.
        else → intersection of token.allowed_tenants with what exists.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        _ = ListTenantsPayload.model_validate(unit.payload or {})

        from contextunity.core.tokens import ContextToken

        if not isinstance(token, ContextToken):
            raise SecurityError(message="Missing ContextToken for ListTenants")

        # Query distinct tenant IDs from agent_traces using admin connection
        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(
                conn,
                """
                SELECT tenant_id,
                       COUNT(*) AS trace_count
                FROM agent_traces
                GROUP BY tenant_id
                ORDER BY tenant_id
                """,
                {},
            )

        # Filter by allowed_tenants when caller does not have admin:all
        result_tenants: list[Any] = []
        for row in rows:
            tid = str(row.get("tenant_id") or "")
            if not tid:
                continue
            if _token_can_view_tenant(token, tid):
                result_tenants.append(
                    {
                        "id": tid,
                        "trace_count": int(row.get("trace_count") or 0),
                    }
                )

        return make_response(
            payload={"tenants": result_tenants},
            parent_unit=unit,
        )

    @grpc_error_handler
    async def AdminSearchTraces(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Cross-tenant trace search.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminSearchTracesPayload.model_validate(unit.payload or {})

        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminSearchTraces")

        # Build admin query
        conditions: list[str] = []
        qparams: dict[str, object] = {}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant

        if params.agent_id:
            conditions.append("agent_id = %(agent_id)s")
            qparams["agent_id"] = params.agent_id

        if params.hours is not None:
            conditions.append("created_at > NOW() - make_interval(hours => %(hours)s)")
            qparams["hours"] = params.hours

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        qparams["limit"] = params.limit
        qparams["offset"] = params.offset

        query = f"""
            SELECT id::text, tenant_id, agent_id, session_id, user_id,
                   graph_name, tool_calls, token_usage, timing_ms,
                   security_flags, metadata, provenance, created_at::text
            FROM agent_traces
            {where}
            ORDER BY created_at DESC
            LIMIT %(limit)s OFFSET %(offset)s
        """

        count_query = f"SELECT COUNT(*) AS total FROM agent_traces {where}"

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(conn, query, qparams)
            count_rows = await _fetch_all(conn, count_query, {k: v for k, v in qparams.items() if k not in ("limit", "offset")})

        total = int((count_rows[0].get("total") or 0) if count_rows else 0)

        traces: list[Any] = [
            {
                "id": str(row.get("id") or ""),
                "tenant_id": str(row.get("tenant_id") or ""),
                "agent_id": str(row.get("agent_id") or ""),
                "session_id": str(row.get("session_id") or ""),
                "user_id": str(row.get("user_id") or ""),
                "graph_name": str(row.get("graph_name") or ""),
                "tool_calls": row.get("tool_calls") or [],
                "token_usage": row.get("token_usage") or {},
                "timing_ms": row.get("timing_ms"),
                "security_flags": row.get("security_flags") or {},
                "metadata": row.get("metadata") or {},
                "provenance": row.get("provenance") or [],
                "created_at": str(row.get("created_at") or ""),
            }
            for row in rows
        ]

        return make_response(
            payload={"traces": traces, "total": total},
            parent_unit=unit,
        )

    @grpc_error_handler
    async def AdminGetTraceDetails(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Get full trace details by trace_id (cross-tenant, admin-only)."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetTraceDetailsPayload.model_validate(unit.payload or {})

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(
                conn,
                """
                SELECT id::text, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, provenance, created_at::text
                FROM agent_traces
                WHERE id::text = %(trace_id)s
                LIMIT 1
                """,
                {"trace_id": params.trace_id},
            )

        if not rows:
            return make_response(payload={"trace": None}, parent_unit=unit)

        row = rows[0]
        # Tenant scope is only knowable post-fetch for by-id lookups: a token
        # scoped to tenant A must not read tenant B's trace. Return None (do not
        # reveal existence) when the trace's tenant is outside the caller's scope.
        if not _token_can_view_tenant(token, str(row.get("tenant_id") or "")):
            return make_response(payload={"trace": None}, parent_unit=unit)

        trace: dict[str, Any] = {
            "id": str(row.get("id") or ""),
            "tenant_id": str(row.get("tenant_id") or ""),
            "agent_id": str(row.get("agent_id") or ""),
            "session_id": str(row.get("session_id") or ""),
            "user_id": str(row.get("user_id") or ""),
            "graph_name": str(row.get("graph_name") or ""),
            "tool_calls": row.get("tool_calls") or [],
            "token_usage": row.get("token_usage") or {},
            "timing_ms": row.get("timing_ms"),
            "security_flags": row.get("security_flags") or {},
            "metadata": row.get("metadata") or {},
            "provenance": row.get("provenance") or [],
            "created_at": str(row.get("created_at") or ""),
        }
        return make_response(payload={"trace": trace}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetSystemAnalytics(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Cross-tenant system analytics aggregates.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetSystemAnalyticsPayload.model_validate(unit.payload or {})

        resolved_tenant = _require_admin_tenant_scope(
            token, params.tenant_id, "AdminGetSystemAnalytics"
        )

        conditions: list[str] = []
        qparams: dict[str, object] = {}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant

        if params.hours is not None:
            conditions.append("created_at > NOW() - make_interval(hours => %(hours)s)")
            qparams["hours"] = params.hours

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        query = f"""
            SELECT
                COUNT(*) AS total_traces,
                AVG(timing_ms)::bigint AS avg_timing_ms,
                COUNT(DISTINCT tenant_id) AS unique_tenants,
                COUNT(DISTINCT session_id) AS unique_sessions,
                COUNT(DISTINCT user_id) AS unique_users,
                COALESCE(SUM((token_usage->>'input_tokens')::numeric::bigint), 0) AS total_input_tokens,
                COALESCE(SUM((token_usage->>'output_tokens')::numeric::bigint), 0) AS total_output_tokens
            FROM agent_traces
            {where}
        """

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(conn, query, qparams)

        row: Any = rows[0] if rows else {}
        analytics: dict[str, Any] = {
            "total_traces": int(row.get("total_traces") or 0),
            "avg_timing_ms": int(row.get("avg_timing_ms") or 0),
            "unique_tenants": int(row.get("unique_tenants") or 0),
            "unique_sessions": int(row.get("unique_sessions") or 0),
            "unique_users": int(row.get("unique_users") or 0),
            "total_input_tokens": int(row.get("total_input_tokens") or 0),
            "total_output_tokens": int(row.get("total_output_tokens") or 0),
        }
        return make_response(payload={"analytics": analytics}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetMemoryLayerStats(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Cross-tenant memory layer stats.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetMemoryLayerStatsPayload.model_validate(unit.payload or {})

        resolved_tenant = _require_admin_tenant_scope(
            token, params.tenant_id, "AdminGetMemoryLayerStats"
        )

        conditions: list[str] = []
        qparams: dict[str, object] = {}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        # Episode counts
        ep_query = f"SELECT COUNT(*) AS total FROM episodic_events {where}"

        # Knowledge node counts
        kn_query = f"SELECT COUNT(*) AS total FROM knowledge_nodes {where}"

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            ep_rows = await _fetch_all(conn, ep_query, qparams)
            kn_rows = await _fetch_all(conn, kn_query, qparams)

        episode_count = int((ep_rows[0].get("total") or 0) if ep_rows else 0)
        knowledge_count = int((kn_rows[0].get("total") or 0) if kn_rows else 0)

        layer_stats = {
            "episodes": {"count": episode_count},
            "knowledge_nodes": {"count": knowledge_count},
        }

        # Filter to requested layer
        if params.layer:
            layer_stats = {params.layer: layer_stats.get(params.layer, {})}

        return make_response(payload={"layer_stats": layer_stats}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetFilterOptions(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Distinct filter values from agent_traces for admin UI dropdowns.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetFilterOptionsPayload.model_validate(unit.payload or {})
        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminGetFilterOptions")

        # Each column is a fixed allow-listed identifier — safe to f-string.
        # Values are passed via named params.
        _COLS = [
            ("agent_id", "agent_ids"),
            ("tenant_id", "tenant_ids"),
            ("graph_name", "graph_names"),
            ("user_id", "user_ids"),
        ]

        qparams: dict[str, object] = {}
        if resolved_tenant:
            qparams["tenant_id"] = resolved_tenant
        tenant_clause = "AND tenant_id = %(tenant_id)s" if resolved_tenant else ""

        filter_options: dict[str, list[str]] = {}

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            for col, key in _COLS:
                query = (
                    f"SELECT DISTINCT {col} FROM agent_traces "
                    f"WHERE {col} IS NOT NULL AND {col} != '' {tenant_clause} "
                    f"ORDER BY {col} LIMIT 100"
                )
                rows = await _fetch_all(conn, query, qparams)
                filter_options[key] = [str(row[col]) for row in rows if row.get(col)]

        return make_response(payload={"filter_options": filter_options}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetSessionTraces(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Fetch all traces for a given session_id (cross-tenant, admin-only).

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetSessionTracesPayload.model_validate(unit.payload or {})
        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminGetSessionTraces")

        conditions: list[str] = ["session_id = %(session_id)s"]
        qparams: dict[str, object] = {"session_id": params.session_id}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant

        where = "WHERE " + " AND ".join(conditions)

        query = f"""
            SELECT id::text, tenant_id, agent_id, session_id, user_id,
                   graph_name, tool_calls, token_usage, timing_ms,
                   security_flags, metadata, provenance, created_at::text
            FROM agent_traces
            {where}
            ORDER BY created_at DESC
            LIMIT 200
        """

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(conn, query, qparams)

        traces: list[Any] = [
            {
                "id": str(row.get("id") or ""),
                "tenant_id": str(row.get("tenant_id") or ""),
                "agent_id": str(row.get("agent_id") or ""),
                "session_id": str(row.get("session_id") or ""),
                "user_id": str(row.get("user_id") or ""),
                "graph_name": str(row.get("graph_name") or ""),
                "tool_calls": row.get("tool_calls") or [],
                "token_usage": row.get("token_usage") or {},
                "timing_ms": row.get("timing_ms"),
                "security_flags": row.get("security_flags") or {},
                "metadata": row.get("metadata") or {},
                "provenance": row.get("provenance") or [],
                "created_at": str(row.get("created_at") or ""),
            }
            for row in rows
        ]

        return make_response(payload={"traces": traces}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetRelatedEpisodes(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Fetch episodic_events related to a trace by trace_id (cross-tenant).

        Tenant scope is resolved from the trace's own tenant_id after fetch.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetRelatedEpisodesPayload.model_validate(unit.payload or {})

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            # First resolve the trace's tenant to enforce scope.
            tenant_rows = await _fetch_all(
                conn,
                "SELECT tenant_id FROM agent_traces WHERE id::text = %(trace_id)s LIMIT 1",
                {"trace_id": params.trace_id},
            )
            if not tenant_rows:
                return make_response(payload={"episodes": []}, parent_unit=unit)

            trace_tenant = str(tenant_rows[0].get("tenant_id") or "")
            if not _token_can_view_tenant(token, trace_tenant):
                return make_response(payload={"episodes": []}, parent_unit=unit)

            ep_query = """
                SELECT e.id::text, e.tenant_id, e.user_id, e.session_id,
                       e.content, e.metadata, e.created_at::text
                FROM episodic_events e
                JOIN agent_traces t ON t.tenant_id = e.tenant_id
                WHERE t.id::text = %(trace_id)s
                  AND (
                      e.metadata->>'trace_id' = %(trace_id)s
                      OR ABS(EXTRACT(EPOCH FROM (t.created_at - e.created_at))) < 2
                  )
                ORDER BY e.created_at DESC
            """
            ep_rows = await _fetch_all(conn, ep_query, {"trace_id": params.trace_id})

        episodes: list[Any] = [
            {
                "id": str(row.get("id") or ""),
                "tenant_id": str(row.get("tenant_id") or ""),
                "user_id": str(row.get("user_id") or ""),
                "session_id": str(row.get("session_id") or ""),
                "content": row.get("content") or "",
                "metadata": row.get("metadata") or {},
                "created_at": str(row.get("created_at") or ""),
            }
            for row in ep_rows
        ]

        return make_response(payload={"episodes": episodes}, parent_unit=unit)

    @grpc_error_handler
    async def AdminSearchEpisodes(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Cross-tenant episodic event search with pagination.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminSearchEpisodesPayload.model_validate(unit.payload or {})
        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminSearchEpisodes")

        conditions: list[str] = []
        qparams: dict[str, object] = {}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant
        if params.user_id:
            conditions.append("user_id = %(user_id)s")
            qparams["user_id"] = params.user_id
        if params.session_id:
            conditions.append("session_id = %(session_id)s")
            qparams["session_id"] = params.session_id
        if params.hours is not None:
            conditions.append("created_at > NOW() - make_interval(hours => %(hours)s)")
            qparams["hours"] = params.hours

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        query = f"""
            SELECT id::text, tenant_id, user_id, session_id,
                   content, metadata, created_at::text
            FROM episodic_events
            {where}
            ORDER BY created_at DESC
            LIMIT %(limit)s OFFSET %(offset)s
        """
        count_query = f"SELECT COUNT(*) AS total FROM episodic_events {where}"

        qparams["limit"] = params.limit
        qparams["offset"] = params.offset

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(conn, query, qparams)
            count_rows = await _fetch_all(
                conn,
                count_query,
                {k: v for k, v in qparams.items() if k not in ("limit", "offset")},
            )

        total = int((count_rows[0].get("total") or 0) if count_rows else 0)
        events: list[Any] = [
            {
                "id": str(row.get("id") or ""),
                "tenant_id": str(row.get("tenant_id") or ""),
                "user_id": str(row.get("user_id") or ""),
                "session_id": str(row.get("session_id") or ""),
                "content": row.get("content") or "",
                "metadata": row.get("metadata") or {},
                "created_at": str(row.get("created_at") or ""),
            }
            for row in rows
        ]

        return make_response(payload={"events": events, "total": total}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetKnowledgeNodes(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """List knowledge_nodes with optional tenant/kind filter (cross-tenant).

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetKnowledgeNodesPayload.model_validate(unit.payload or {})
        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminGetKnowledgeNodes")

        conditions: list[str] = []
        qparams: dict[str, object] = {}

        if resolved_tenant:
            conditions.append("tenant_id = %(tenant_id)s")
            qparams["tenant_id"] = resolved_tenant
        if params.kind:
            conditions.append("node_kind = %(kind)s")
            qparams["kind"] = params.kind

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        qparams["limit"] = params.limit

        query = f"""
            SELECT id::text, node_kind, source_type, title,
                   LEFT(content, 200) AS content_preview, tenant_id, created_at::text
            FROM knowledge_nodes
            {where}
            ORDER BY created_at DESC
            LIMIT %(limit)s
        """

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            rows = await _fetch_all(conn, query, qparams)

        nodes = [
            {
                "id": str(row.get("id") or ""),
                "node_kind": str(row.get("node_kind") or ""),
                "source_type": str(row.get("source_type") or ""),
                "title": str(row.get("title") or ""),
                "content_preview": str(row.get("content_preview") or ""),
                "tenant_id": str(row.get("tenant_id") or ""),
                "created_at": str(row.get("created_at") or ""),
            }
            for row in rows
        ]

        return make_response(payload={"nodes": nodes}, parent_unit=unit)

    @grpc_error_handler
    async def AdminGetAnalyticsSummary(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Rich analytics summary with per-hour breakdown, token costs, tool usage.

        tenant_id required unless token has admin:all.
        """
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.ADMIN_READ)
        params = AdminGetAnalyticsSummaryPayload.model_validate(unit.payload or {})
        resolved_tenant = _require_admin_tenant_scope(token, params.tenant_id, "AdminGetAnalyticsSummary")

        base_qparams: dict[str, object] = {}
        # Composite base clause (tenant scope + optional time window). Every
        # query below ANDs ``tcond`` as a single conjunctive expression, so
        # honouring ``hours`` only requires extending this clause.
        _base_clauses: list[str] = []
        if resolved_tenant:
            _base_clauses.append("tenant_id = %(tenant_id)s")
            base_qparams["tenant_id"] = resolved_tenant
        if params.hours is not None:
            _base_clauses.append("created_at > NOW() - make_interval(hours => %(hours)s)")
            base_qparams["hours"] = params.hours

        tcond = " AND ".join(_base_clauses)

        def _and(extra: str) -> str:
            """Compose tcond into a WHERE or AND clause."""
            if tcond and extra:
                return f"WHERE {extra} AND {tcond}"
            elif extra:
                return f"WHERE {extra}"
            elif tcond:
                return f"WHERE {tcond}"
            return ""

        def _where() -> str:
            return f"WHERE {tcond}" if tcond else ""

        async with await self.storage.tenant_connection("*", user_id="*") as conn:


            # total_traces
            rows = await _fetch_all(
                conn,
                f"SELECT COUNT(*) AS n FROM agent_traces {_where()}",
                base_qparams,
            )
            total_traces = int((rows[0].get("n") or 0) if rows else 0)

            if total_traces == 0:
                analytics = {
                    "total_traces": 0,
                    "traces_24h": 0,
                    "traces_1h": 0,
                    "avg_timing_ms": 0,
                    "p95_timing_ms": 0,
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "total_tokens": 0,
                    "tokens_24h_in": 0,
                    "tokens_24h_out": 0,
                    "tokens_24h_total": 0,
                    "unique_sessions": 0,
                    "unique_users": 0,
                    "tool_usage": {},
                    "traces_per_hour": [],
                    "security_event_count": 0,
                    "total_cost": 0.0,
                    "cost_24h_total": 0.0,
                }
                return make_response(payload={"analytics": analytics}, parent_unit=unit)

            # traces_24h
            _cond_24h = "created_at > NOW() - INTERVAL '1 day'"
            _cond_1h = "created_at > NOW() - INTERVAL '1 hour'"
            rows = await _fetch_all(
                conn,
                f"SELECT COUNT(*) AS n FROM agent_traces {_and(_cond_24h)}",
                base_qparams,
            )
            traces_24h = int((rows[0].get("n") or 0) if rows else 0)

            # traces_1h
            rows = await _fetch_all(
                conn,
                f"SELECT COUNT(*) AS n FROM agent_traces {_and(_cond_1h)}",
                base_qparams,
            )
            traces_1h = int((rows[0].get("n") or 0) if rows else 0)

            # avg_timing_ms
            rows = await _fetch_all(
                conn,
                f"SELECT AVG(timing_ms)::int AS n FROM agent_traces {_where()}",
                base_qparams,
            )
            avg_timing_ms = int((rows[0].get("n") or 0) if rows else 0)

            # p95_timing_ms
            rows = await _fetch_all(
                conn,
                "SELECT PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY timing_ms)::int AS n "
                "FROM agent_traces WHERE timing_ms IS NOT NULL"
                + (f" AND {tcond}" if tcond else ""),
                base_qparams,
            )
            p95_timing_ms = int((rows[0].get("n") or 0) if rows else 0)

            # total_input_tokens / total_output_tokens
            rows = await _fetch_all(
                conn,
                f"SELECT COALESCE(SUM((token_usage->>'input_tokens')::numeric::bigint),0) AS i, "
                f"COALESCE(SUM((token_usage->>'output_tokens')::numeric::bigint),0) AS o "
                f"FROM agent_traces {_where()}",
                base_qparams,
            )
            total_input_tokens = int((rows[0].get("i") or 0) if rows else 0)
            total_output_tokens = int((rows[0].get("o") or 0) if rows else 0)

            # tokens_24h_in / tokens_24h_out
            rows = await _fetch_all(
                conn,
                f"SELECT COALESCE(SUM((token_usage->>'input_tokens')::numeric::bigint),0) AS i, "
                f"COALESCE(SUM((token_usage->>'output_tokens')::numeric::bigint),0) AS o "
                f"FROM agent_traces {_and(_cond_24h)}",
                base_qparams,
            )
            tokens_24h_in = int((rows[0].get("i") or 0) if rows else 0)
            tokens_24h_out = int((rows[0].get("o") or 0) if rows else 0)

            # unique_sessions
            rows = await _fetch_all(
                conn,
                "SELECT COUNT(DISTINCT session_id) AS n FROM agent_traces "
                "WHERE session_id IS NOT NULL AND session_id != ''"
                + (f" AND {tcond}" if tcond else ""),
                base_qparams,
            )
            unique_sessions = int((rows[0].get("n") or 0) if rows else 0)

            # unique_users
            rows = await _fetch_all(
                conn,
                "SELECT COUNT(DISTINCT user_id) AS n FROM agent_traces "
                "WHERE user_id IS NOT NULL AND user_id != ''"
                + (f" AND {tcond}" if tcond else ""),
                base_qparams,
            )
            unique_users = int((rows[0].get("n") or 0) if rows else 0)

            # tool_usage (top 10) — comma join with jsonb_array_elements
            tool_where = "WHERE tool->>'tool' IS NOT NULL AND tool->>'tool' != ''"
            if tcond:
                tool_where += f" AND {tcond}"
            rows = await _fetch_all(
                conn,
                f"SELECT tool->>'tool' AS tool_name, COUNT(*) AS n "
                f"FROM agent_traces, jsonb_array_elements(tool_calls) AS tool "
                f"{tool_where} "
                f"GROUP BY tool_name ORDER BY n DESC LIMIT 10",
                base_qparams,
            )
            tool_usage = {str(row["tool_name"]): int(row["n"]) for row in rows if row.get("tool_name")}

            # traces_per_hour (last 24h)
            rows = await _fetch_all(
                conn,
                f"SELECT date_trunc('hour', created_at) AS hour, COUNT(*) AS n "
                f"FROM agent_traces {_and(_cond_24h)} "
                f"GROUP BY hour ORDER BY hour",
                base_qparams,
            )
            traces_per_hour: list[Any] = []
            for row in rows:
                h = row.get("hour")
                if h is not None and hasattr(h, "strftime"):
                    hour_str = h.strftime("%H:%M")
                else:
                    hour_str = str(h) if h is not None else ""
                traces_per_hour.append({"hour": hour_str, "count": int(row.get("n") or 0)})

            # security_event_count
            rows = await _fetch_all(
                conn,
                "SELECT COUNT(*) AS n FROM agent_traces "
                "WHERE jsonb_array_length(COALESCE(security_flags->'events','[]'::jsonb)) > 0"
                + (f" AND {tcond}" if tcond else ""),
                base_qparams,
            )
            security_event_count = int((rows[0].get("n") or 0) if rows else 0)

            # total_cost
            rows = await _fetch_all(
                conn,
                f"SELECT COALESCE(SUM((token_usage->>'total_cost')::numeric),0) AS n "
                f"FROM agent_traces {_where()}",
                base_qparams,
            )
            total_cost = float((rows[0].get("n") or 0) if rows else 0)

            # cost_24h_total
            rows = await _fetch_all(
                conn,
                f"SELECT COALESCE(SUM((token_usage->>'total_cost')::numeric),0) AS n "
                f"FROM agent_traces {_and(_cond_24h)}",
                base_qparams,
            )
            cost_24h_total = float((rows[0].get("n") or 0) if rows else 0)

        analytics: dict[str, Any] = {
            "total_traces": total_traces,
            "traces_24h": traces_24h,
            "traces_1h": traces_1h,
            "avg_timing_ms": avg_timing_ms,
            "p95_timing_ms": p95_timing_ms,
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
            "total_tokens": total_input_tokens + total_output_tokens,
            "tokens_24h_in": tokens_24h_in,
            "tokens_24h_out": tokens_24h_out,
            "tokens_24h_total": tokens_24h_in + tokens_24h_out,
            "unique_sessions": unique_sessions,
            "unique_users": unique_users,
            "tool_usage": tool_usage,
            "traces_per_hour": traces_per_hour,
            "security_event_count": security_event_count,
            "total_cost": total_cost,
            "cost_24h_total": cost_24h_total,
        }

        return make_response(payload={"analytics": analytics}, parent_unit=unit)


__all__ = ["AdminHandlersMixin"]
