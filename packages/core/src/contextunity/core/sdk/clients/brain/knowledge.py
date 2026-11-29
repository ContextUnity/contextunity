"""Knowledge methods - search, upsert, KG relations.

All operations are delegated to the Brain gRPC service.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellGraphTraversal,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    decode_create_cell_edges_result,
    decode_revise_cell_edges_result,
    decode_traverse_cell_graph_result,
    encode_create_cell_edges,
    encode_revise_cell_edges,
    encode_traverse_cell_graph,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    decode_cell_source_command,
    decode_cell_source_result_from_contextunit,
    decode_delete_cell_source_command,
    encode_cell_source_command,
    encode_delete_cell_source_command,
)
from contextunity.core.context_retrieval import (
    RetrieveContextRequest,
    RetrieveContextResult,
    decode_retrieve_context_result,
    encode_retrieve_context_request,
)
from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.clients.brain.search_cells import (
    decode_search_cells,
    encode_search_cells_request,
)
from contextunity.core.sdk.payload import copy_wire_payload
from contextunity.core.search_cells import (
    CellKind,
    CellVisibility,
    RetrievalStrategy,
    SearchCellsMetadataFilter,
    SearchCellsRequest,
    SearchCellsResult,
    SearchScope,
)
from contextunity.core.types import ContextUnitPayload, JsonDict

from ...contextunit import ContextUnit

if TYPE_CHECKING:
    from .base import BrainClientBase as _MixinBase
else:
    _MixinBase = object


class KnowledgeMixin(_MixinBase):
    """Mixin with core knowledge operations via gRPC."""

    async def retrieve_context(self, request: RetrieveContextRequest) -> RetrieveContextResult:
        """Retrieve bounded graph-first context through Brain's unary contract."""
        unit = ContextUnit(
            payload=encode_retrieve_context_request(request),
            provenance=["sdk:brain_client:retrieve_context"],
        )
        with wrap_client_error("Brain", "RetrieveContext"):
            response = await self._stub.RetrieveContext(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_retrieve_context_result(ContextUnit.from_protobuf(response).payload)

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        cell_kinds: tuple[CellKind, ...] = (),
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
        retrieval_strategy: RetrievalStrategy = "semantic",
    ) -> SearchCellsResult:
        """Run the sole canonical SearchCells RPC and validate its full stream."""
        request = SearchCellsRequest(
            tenant_id=tenant_id,
            query_text=query_text,
            scope=scope,
            cell_kinds=cell_kinds,
            source_types=source_types,
            metadata_filter=metadata_filter or SearchCellsMetadataFilter(),
            limit=limit,
            retrieval_strategy=retrieval_strategy,
        )
        unit = ContextUnit(
            payload=encode_search_cells_request(request),
            provenance=["sdk:brain_client:search_cells"],
        )
        req = unit.to_protobuf(self._cu_pb2)

        async def response_units() -> AsyncIterator[ContextUnit]:
            async for response_pb in self._stub.SearchCells(
                req,
                metadata=self._get_metadata(),
            ):
                yield ContextUnit.from_protobuf(response_pb)

        with wrap_client_error("Brain", "SearchCells"):
            return await decode_search_cells(response_units(), limit=request.limit)

    async def ingest_document(
        self,
        *,
        command: CellSourceCommand | ContextUnitPayload,
    ) -> CellSourceResult:
        """Apply one complete normalized source revision through Brain."""
        validated = command if isinstance(command, CellSourceCommand) else decode_cell_source_command(command)
        unit = ContextUnit(
            payload=encode_cell_source_command(validated),
            provenance=["sdk:brain_client:ingest_document"],
        )
        req = unit.to_protobuf(self._cu_pb2)
        with wrap_client_error("Brain", "IngestDocument"):
            response_pb = await self._stub.IngestDocument(req, metadata=self._get_metadata())
        return decode_cell_source_result_from_contextunit(ContextUnit.from_protobuf(response_pb).payload)

    async def create_cell_edges(self, request: CreateCellEdgesInput) -> CellEdgeBatchResult:
        """Create a complete atomic batch of new logical CellEdges."""
        unit = ContextUnit(
            payload=encode_create_cell_edges(request),
            provenance=["sdk:brain_client:create_cell_edges"],
        )
        with wrap_client_error("Brain", "CreateCellEdges"):
            response = await self._stub.CreateCellEdges(
                unit.to_protobuf(self._cu_pb2),
                metadata=self._get_metadata(),
            )
        return decode_create_cell_edges_result(ContextUnit.from_protobuf(response).payload)

    async def revise_cell_edges(self, request: ReviseCellEdgesInput) -> CellEdgeBatchResult:
        """Append complete immutable CellEdge revisions by expected head."""
        unit = ContextUnit(
            payload=encode_revise_cell_edges(request),
            provenance=["sdk:brain_client:revise_cell_edges"],
        )
        with wrap_client_error("Brain", "ReviseCellEdges"):
            response = await self._stub.ReviseCellEdges(
                unit.to_protobuf(self._cu_pb2),
                metadata=self._get_metadata(),
            )
        return decode_revise_cell_edges_result(ContextUnit.from_protobuf(response).payload)

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
        """Read authorized CellEdge topology without Cell content projection."""
        unit = ContextUnit(
            payload=encode_traverse_cell_graph(request),
            provenance=["sdk:brain_client:traverse_cell_graph"],
        )
        with wrap_client_error("Brain", "TraverseCellGraph"):
            response = await self._stub.TraverseCellGraph(
                unit.to_protobuf(self._cu_pb2),
                metadata=self._get_metadata(),
            )
        return decode_traverse_cell_graph_result(ContextUnit.from_protobuf(response).payload)

    async def upsert_cell(
        self,
        *,
        cell_kind: CellKind,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str | None = None,
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> ContextUnitPayload:
        """Upsert a canonical BrainCell using content hash for idempotency and source metadata."""
        payload: ContextUnitPayload = {
            "cell_kind": cell_kind,
            "content": content,
            "metadata": metadata or {},
            "confidence": confidence,
            "visibility": visibility,
        }
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if cell_id is not None:
            payload["cell_id"] = cell_id
        if user_id is not None:
            payload["user_id"] = user_id
        if scope_path is not None:
            payload["scope_path"] = scope_path
        if content_hash is not None:
            payload["content_hash"] = content_hash
        if source_type is not None:
            payload["source_type"] = source_type
        if source_ref is not None:
            payload["source_ref"] = source_ref
        unit = ContextUnit(payload=payload, provenance=["sdk:brain_client:upsert_cell"])
        req = unit.to_protobuf(self._cu_pb2)
        with wrap_client_error("Brain", "UpsertCell"):
            response_pb = await self._stub.UpsertCell(req, metadata=self._get_metadata())
        return copy_wire_payload(ContextUnit.from_protobuf(response_pb).payload)

    async def query_cells(
        self,
        *,
        tenant_id: str | None = None,
        subject: CellSourceSubject | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        offset: int = 0,
        user_id: str | None = None,
    ) -> list[ContextUnitPayload]:
        """Query canonical BrainCells with optional visibility and exact subject filters."""
        if subject is not None:
            if tenant_id is not None and tenant_id != subject.tenant_id:
                raise ValueError("query subject tenant_id must match tenant_id")
            tenant_id = subject.tenant_id
        payload: ContextUnitPayload = {
            "query_text": query_text,
            "cell_kind": cell_kind,
            "source_type": source_type,
            "scope_path": scope_path,
            "metadata_filter": metadata_filter or {},
            "limit": limit,
            "offset": offset,
        }
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if user_id is not None:
            payload["user_id"] = user_id
        if subject is not None:
            payload["subject"] = subject.model_dump(mode="json")
        unit = ContextUnit(payload=payload, provenance=["sdk:brain_client:query_cells"])
        req = unit.to_protobuf(self._cu_pb2)
        out: list[ContextUnitPayload] = []
        with wrap_client_error("Brain", "QueryCells"):
            async for response_pb in self._stub.QueryCells(req, metadata=self._get_metadata()):
                out.append(copy_wire_payload(ContextUnit.from_protobuf(response_pb).payload))
        return out

    async def query_all_cells(
        self,
        *,
        tenant_id: str | None = None,
        subject: CellSourceSubject | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        user_id: str | None = None,
        max_items: int = 10_000,
        page_size: int = 100,
        max_response_bytes: int | None = None,
    ) -> list[ContextUnitPayload]:
        """Read a bounded complete cell result set through QueryCells pagination."""
        if max_items < 1 or page_size < 1 or page_size > 100:
            raise ValueError("query_all_cells requires max_items >= 1 and 1 <= page_size <= 100")
        if max_response_bytes is not None and max_response_bytes < 1:
            raise ValueError("query_all_cells requires max_response_bytes >= 1")
        records: list[ContextUnitPayload] = []
        response_bytes = 0
        offset = 0
        while len(records) < max_items:
            requested = min(page_size, max_items - len(records))
            page = await self.query_cells(
                tenant_id=tenant_id,
                subject=subject,
                query_text=query_text,
                cell_kind=cell_kind,
                source_type=source_type,
                scope_path=scope_path,
                metadata_filter=metadata_filter,
                user_id=user_id,
                limit=requested,
                offset=offset,
            )
            if max_response_bytes is not None:
                for record in page:
                    response_bytes += len(json_dumps(record, ensure_ascii=False).encode())
                    if response_bytes > max_response_bytes:
                        raise ValueError("query_all_cells response byte budget exceeded")
            records.extend(page)
            if len(page) < requested:
                break
            offset += len(page)
        return records

    async def get_cell(
        self, *, cell_id: str, tenant_id: str | None = None, user_id: str | None = None
    ) -> ContextUnitPayload | None:
        """Retrieve a single canonical BrainCell by ID."""
        payload: ContextUnitPayload = {"cell_id": cell_id}
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        if user_id is not None:
            payload["user_id"] = user_id
        unit = ContextUnit(payload=payload, provenance=["sdk:brain_client:get_cell"])
        req = unit.to_protobuf(self._cu_pb2)
        try:
            response_pb = await self._stub.GetCell(req, metadata=self._get_metadata())
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.NOT_FOUND:
                return None
            with wrap_client_error("Brain", "GetCell"):
                raise
        return copy_wire_payload(ContextUnit.from_protobuf(response_pb).payload)

    async def delete_document(
        self,
        *,
        command: DeleteCellSourceCommand | ContextUnitPayload,
    ) -> CellSourceResult:
        """Logically delete one exact source head; purge remains policy-gated."""
        validated = (
            command if isinstance(command, DeleteCellSourceCommand) else decode_delete_cell_source_command(command)
        )
        unit = ContextUnit(
            payload=encode_delete_cell_source_command(validated),
            provenance=["sdk:brain_client:delete_document"],
        )
        req = unit.to_protobuf(self._cu_pb2)
        with wrap_client_error("Brain", "DeleteDocument"):
            response_pb = await self._stub.DeleteDocument(
                req,
                metadata=self._get_metadata(),
            )
        return decode_cell_source_result_from_contextunit(ContextUnit.from_protobuf(response_pb).payload)


__all__ = ["KnowledgeMixin"]
