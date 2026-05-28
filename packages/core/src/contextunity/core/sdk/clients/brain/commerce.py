"""Commerce methods - DuckDB matching and taxonomy operations.

Product CRUD (DealerProduct, enrichment) is handled by the Commerce
extension (Django) directly — NOT via Brain gRPC. Brain only provides:
- Taxonomy embeddings (catalog_taxonomy table)
- DuckDB fast matching on Parquet catalogs (MatchDuckDB RPC)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.sdk.responses import DuckDBMatchResult

from ...contextunit import ContextUnit

if TYPE_CHECKING:
    from typing import List

    from .base import BrainClientBase as _MixinBase
else:
    _MixinBase = object


class CommerceMixin(_MixinBase):
    """Mixin with Commerce/Gardener operations on BrainClient.

    Only includes methods that genuinely belong on Brain:
    - match_duckdb: DuckDB fast matching via BrainService RPC
    """

    async def match_duckdb(
        self,
        tenant_id: str,
        unmatched_url: str,
        canonical_url: str,
        leftovers_put_url: str,
        trace_id: str | None = None,
        parent_provenance: "List[str] | None" = None,
    ) -> DuckDBMatchResult:
        """Execute DuckDB fast matching over Parquet catalogs.

        Args:
            tenant_id: Tenant identifier.
            unmatched_url: Presigned URI or path to unmatched products parquet.
            canonical_url: Presigned URI or path to canonical products parquet.
            leftovers_put_url: Presigned URI for DuckDB to PUT unmatched leftovers to storage.
            trace_id: Optional trace ID.
            parent_provenance: Optional provenance chain.

        Returns:
            Dictionary containing 'duckdb_matches' (list) and 'duckdb_leftovers_count' (int).
        """
        from uuid import UUID

        provenance = list(parent_provenance) if parent_provenance else []
        provenance.append("sdk:brain_client:match_duckdb")

        kwargs: dict[str, Any] = {}
        if trace_id:
            kwargs["trace_id"] = UUID(trace_id)

        unit = ContextUnit(
            payload={
                "tenant_id": tenant_id,
                "unmatched_url": unmatched_url,
                "canonical_url": canonical_url,
                "leftovers_put_url": leftovers_put_url,
            },
            provenance=provenance,
            **kwargs,
        )

        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata()
        with wrap_client_error("Brain", "MatchDuckDB"):
            response_pb = await self._stub.MatchDuckDB(req, metadata=grpc_metadata)
        result = ContextUnit.from_protobuf(response_pb)
        return DuckDBMatchResult(**result.payload)


__all__ = ["CommerceMixin"]
