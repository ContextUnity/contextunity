"""SDK surface for canonical curated Markdown Engrams."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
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


__all__ = ("EngramMixin",)
