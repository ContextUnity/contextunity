"""Test double: BrainAdminClient API backed by local SQLite AdminQueryProtocol."""

from __future__ import annotations

from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.sqlite import SqliteVecStorageBackend
from contextunity.core.types import ContextUnitPayload, JsonDict


class SqliteAdminStorageClient:
    """Minimal BrainAdminClient-shaped adapter for dashboard integration tests."""

    def __init__(self, storage: SqliteVecStorageBackend) -> None:
        self._ops = create_admin_ops(storage)

    async def list_tenants(self) -> list[JsonDict]:
        return await self._ops.list_tenants()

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
        _ = service, status
        traces, total = await self._ops.search_traces(
            tenant_id=tenant_id,
            agent_id=agent_id,
            hours=hours,
            limit=limit,
            offset=offset,
        )
        return {"traces": traces, "total": total}

    async def admin_get_trace_details(self, trace_id: str) -> JsonDict | None:
        return await self._ops.get_trace_details(trace_id)

    async def admin_get_system_analytics(
        self,
        *,
        tenant_id: str | None = None,
        hours: int | None = None,
    ) -> JsonDict:
        return await self._ops.get_system_analytics(tenant_id=tenant_id, hours=hours)

    async def admin_get_memory_layer_stats(
        self,
        *,
        tenant_id: str | None = None,
        layer: str | None = None,
    ) -> JsonDict:
        stats = await self._ops.get_memory_layer_stats(tenant_id=tenant_id)
        if layer:
            return {layer: stats.get(layer, {})}
        return stats

    async def get_analytics_summary(
        self,
        *,
        tenant_id: str | None = None,
        hours: int | None = None,
    ) -> JsonDict:
        return await self._ops.get_analytics_summary(tenant_id=tenant_id, hours=hours)

    async def get_filter_options(self, *, tenant_id: str | None = None) -> JsonDict:
        return await self._ops.get_filter_options(tenant_id=tenant_id)

    async def get_session_traces(
        self,
        session_id: str,
        *,
        tenant_id: str | None = None,
    ) -> list[JsonDict]:
        return await self._ops.get_session_traces(session_id=session_id, tenant_id=tenant_id)

    async def get_related_episodes(self, trace_id: str) -> list[JsonDict]:
        return await self._ops.get_related_episodes(trace_id)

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
        events, total = await self._ops.search_episodes(
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            hours=hours,
            limit=limit,
            offset=offset,
        )
        return {"events": events, "total": total}

    async def get_knowledge_nodes(
        self,
        *,
        tenant_id: str | None = None,
        kind: str | None = None,
        limit: int = 50,
    ) -> list[JsonDict]:
        return await self._ops.get_knowledge_nodes(
            tenant_id=tenant_id,
            kind=kind,
            limit=limit,
        )

    async def close(self) -> None:
        return None

    async def __aenter__(self) -> SqliteAdminStorageClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()


__all__ = ["SqliteAdminStorageClient"]
