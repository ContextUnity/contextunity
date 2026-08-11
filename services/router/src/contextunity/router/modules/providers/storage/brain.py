"""Brain provider backed by the canonical BrainCell SDK surface."""

from __future__ import annotations

from typing import override

from contextunity.core import BrainClient, ContextUnit, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError, SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_json_dict, get_str
from contextunity.core.search_cells import SearchCell, SearchScope
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.core.brain_token import get_brain_service_token
from contextunity.router.core.config import get_core_config
from contextunity.router.core.interfaces import BaseProvider, IRead

logger = get_contextunit_logger(__name__)


class BrainProvider(BaseProvider, IRead):
    """Delegate generic Router storage operations to canonical BrainCell APIs."""

    endpoint: str
    _clients: dict[str, BrainClient]
    Permissions: type[Permissions]

    def __init__(self, **kwargs: object) -> None:
        """Resolve the Brain endpoint and initialize a tenant-scoped client cache."""
        _ = kwargs
        config = get_core_config()
        self.endpoint = config.brain_url
        if self.endpoint and self.endpoint.startswith("postgres"):
            raise ConfigurationError(
                "Invalid Brain gRPC endpoint: expected host:port, got a database URL; "
                "check CU_BRAIN_GRPC_URL or service discovery"
            )

        logger.info("Initializing BrainProvider")
        self._clients = {}
        self.Permissions = Permissions

    def _client_for_tenant(self, tenant_id: str) -> BrainClient:
        client = self._clients.get(tenant_id)
        if client is None:
            token = get_brain_service_token(allowed_tenants=(tenant_id,))
            client = BrainClient(host=self.endpoint, token=token)
            self._clients[tenant_id] = client
        return client

    @staticmethod
    def _result_unit(result: SearchCell) -> ContextUnit:
        payload: ContextUnitPayload = {
            "id": result.id,
            "tenant_id": result.tenant_id,
            "cell_kind": result.cell_kind,
            "content": result.content,
            "score": result.score,
            "source_type": result.source_type,
            "confidence": result.confidence,
            "visibility": result.visibility,
            "metadata": result.metadata,
        }
        if result.vector_score is not None:
            payload["vector_score"] = result.vector_score
        if result.text_score is not None:
            payload["text_score"] = result.text_score
        if result.source_ref is not None:
            payload["source_ref"] = result.source_ref
        if result.scope_path is not None:
            payload["scope_path"] = result.scope_path
        if result.content_hash is not None:
            payload["content_hash"] = result.content_hash
        return ContextUnit(payload=payload, provenance=["router:brain_provider:search_cells"])

    @override
    async def read(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: JsonDict | None = None,
    ) -> list[ContextUnit]:
        """Retrieve ranked BrainCells for one explicit tenant."""
        tenant_id = filters.get("tenant_id") if filters else None
        if not isinstance(tenant_id, str) or not tenant_id:
            raise SecurityError("BrainProvider.read requires an explicit tenant_id filter")

        source_types: tuple[str, ...] = ()
        raw_source_types = filters.get("source_types") if filters else None
        if isinstance(raw_source_types, list) and all(
            isinstance(source_type, str) for source_type in raw_source_types
        ):
            source_types = tuple(
                source_type for source_type in raw_source_types if isinstance(source_type, str)
            )
        scope_path = filters.get("scope_path") if filters else None
        scope = (
            SearchScope(mode="exact", path=scope_path)
            if isinstance(scope_path, str) and scope_path
            else SearchScope(mode="tenant")
        )

        result = await self._client_for_tenant(tenant_id).search_cells(
            tenant_id=tenant_id,
            query_text=query,
            scope=scope,
            limit=limit,
            source_types=source_types,
        )
        return [self._result_unit(cell) for cell in result.require_applied()]

    async def upsert(
        self,
        content: str,
        *,
        tenant_id: str,
        source_type: str = "auto_extract",
        metadata: JsonDict | None = None,
    ) -> str:
        """Store one standalone Router-owned document Cell."""
        result = await self._client_for_tenant(tenant_id).upsert_cell(
            cell_kind="document",
            tenant_id=tenant_id,
            content=content,
            source_type=source_type,
            metadata=metadata,
        )
        cell_id = get_str(result, "id")
        if not cell_id:
            raise PlatformServiceError(
                "Brain UpsertCell omitted a cell id",
                code="BRAIN_INVALID_RESPONSE",
            )
        return cell_id

    @override
    async def sink(self, unit: ContextUnit) -> None:
        """Store a ContextUnit as a standalone Router-owned document Cell."""
        tenant_id = get_str(unit.payload, "tenant_id")
        await self.upsert(
            get_str(unit.payload, "content"),
            tenant_id=tenant_id,
            source_type=get_str(unit.payload, "source_type", "auto_extract"),
            metadata=get_json_dict(unit.payload, "metadata"),
        )

    async def close(self) -> None:
        """Close every tenant-scoped Brain client."""
        for client in self._clients.values():
            await client.close()
        self._clients.clear()


__all__ = ["BrainProvider"]
