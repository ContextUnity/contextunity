"""SDK surface for canonical curated Markdown Engrams."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
    decode_resolve_engrams_by_evidence_refs_result,
    encode_resolve_engrams_by_evidence_refs_request,
)
from contextunity.core.engram_view import (
    EngramViewCellsResponse,
    EngramViewExpandResponse,
    EngramViewFocusResponse,
    EngramViewIndex,
    EngramViewRequest,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
    GetEngramViewCellsRequest,
    decode_engram_view_cells_response,
    decode_engram_view_expand_response,
    decode_engram_view_focus_response,
    decode_engram_view_response,
    encode_engram_view_request,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramQuery,
    EngramRecord,
    ProposeEngramInput,
    decode_engram_record,
    encode_engram_command,
    encode_propose_engram_input,
)
from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.search_cells import SearchScope

from ...contextunit import ContextUnit

if TYPE_CHECKING:
    from .base import BrainClientBase as _MixinBase
else:
    _MixinBase = object


class EngramMixin(_MixinBase):
    """Public typed BrainClient operations for curated Engrams."""

    async def curate_engram(self, command: EngramCommand) -> EngramRecord:
        """Create or replay one canonical curated Engram."""
        unit = ContextUnit(
            payload=encode_engram_command(command),
            provenance=["sdk:brain_client:curate_engram"],
        )
        with wrap_client_error("Brain", "CurateEngram"):
            response = await self._stub.CurateEngram(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_record(ContextUnit.from_protobuf(response).payload)

    async def propose_engram(self, proposal: ProposeEngramInput) -> EngramRecord:
        """Create or replay one review-required Engram draft."""
        unit = ContextUnit(
            payload=encode_propose_engram_input(proposal),
            provenance=["sdk:brain_client:propose_engram"],
        )
        with wrap_client_error("Brain", "ProposeEngram"):
            response = await self._stub.ProposeEngram(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_record(ContextUnit.from_protobuf(response).payload)

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        """Read one current authorized Engram within the caller's scope."""
        unit = ContextUnit(
            payload={"engram_id": engram_id, "scope": scope.model_dump(mode="json")},
            provenance=["sdk:brain_client:get_engram"],
        )
        try:
            response = await self._stub.GetEngram(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.NOT_FOUND:
                return None
            with wrap_client_error("Brain", "GetEngram"):
                raise
        return decode_engram_record(ContextUnit.from_protobuf(response).payload)

    async def get_engram_view(self, request: EngramViewRequest) -> EngramViewIndex | None:
        """Read one exact parent-pinned derived view or report it unavailable."""
        unit = ContextUnit(
            payload=encode_engram_view_request(request),
            provenance=["sdk:brain_client:get_engram_view"],
        )
        try:
            response = await self._stub.GetEngramView(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.NOT_FOUND:
                return None
            with wrap_client_error("Brain", "GetEngramView"):
                raise
        return decode_engram_view_response(ContextUnit.from_protobuf(response).payload).view

    async def focus_engram_view(self, request: FocusEngramViewRequest) -> EngramViewFocusResponse:
        """Focus one bounded view line under the same parent pins."""
        unit = ContextUnit(payload=request.model_dump(mode="json"), provenance=["sdk:brain_client:focus_engram_view"])
        with wrap_client_error("Brain", "FocusEngramView"):
            response = await self._stub.FocusEngramView(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_view_focus_response(ContextUnit.from_protobuf(response).payload)

    async def expand_engram_view(self, request: ExpandEngramViewRequest) -> EngramViewExpandResponse:
        """Expand one declared closed evidence reference under complete pins."""
        unit = ContextUnit(payload=request.model_dump(mode="json"), provenance=["sdk:brain_client:expand_engram_view"])
        with wrap_client_error("Brain", "ExpandEngramView"):
            response = await self._stub.ExpandEngramView(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_view_expand_response(ContextUnit.from_protobuf(response).payload)

    async def get_engram_view_cells(self, request: GetEngramViewCellsRequest) -> EngramViewCellsResponse:
        """Return a bounded requested set of view cell references."""
        unit = ContextUnit(
            payload=request.model_dump(mode="json"), provenance=["sdk:brain_client:get_engram_view_cells"]
        )
        with wrap_client_error("Brain", "GetEngramViewCells"):
            response = await self._stub.GetEngramViewCells(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_view_cells_response(ContextUnit.from_protobuf(response).payload)

    async def query_engrams(self, query: EngramQuery | None = None) -> AsyncIterator[EngramRecord]:
        """Stream one bounded page of current authorized Engrams."""
        request = query or EngramQuery()
        unit = ContextUnit(payload=request.model_dump(mode="json"), provenance=["sdk:brain_client:query_engrams"])
        try:
            stream = self._stub.QueryEngrams(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
            async for response in stream:
                yield decode_engram_record(ContextUnit.from_protobuf(response).payload)
        except grpc.RpcError:
            with wrap_client_error("Brain", "QueryEngrams"):
                raise

    async def resolve_engrams_by_evidence_refs(
        self,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Resolve active authorized Engrams from bounded exact evidence references."""
        unit = ContextUnit(
            payload=encode_resolve_engrams_by_evidence_refs_request(request),
            provenance=["sdk:brain_client:resolve_engrams_by_evidence_refs"],
        )
        with wrap_client_error("Brain", "ResolveEngramsByEvidenceRefs"):
            response = await self._stub.ResolveEngramsByEvidenceRefs(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_resolve_engrams_by_evidence_refs_result(ContextUnit.from_protobuf(response).payload)


__all__ = ("EngramMixin",)
