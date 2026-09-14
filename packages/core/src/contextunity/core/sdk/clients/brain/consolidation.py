"""Typed public SDK calls for Brain-owned consolidation runs."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import grpc
from contextunity.core.consolidation import (
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunExplanation,
    decode_consolidation_run,
    decode_consolidation_run_explanation,
    encode_consolidation_request,
)
from contextunity.core.grpc_client_errors import wrap_client_error

from ...contextunit import ContextUnit

if TYPE_CHECKING:
    from .base import BrainClientBase as _MixinBase
else:
    _MixinBase = object


class ConsolidationMixin(_MixinBase):
    """Public Brain calls; the server owns all workflow and curation policy."""

    async def start_consolidation(self, request: ConsolidationRequest) -> ConsolidationRun:
        """Create or resume one owner-authorized consolidation run."""
        unit = ContextUnit(
            payload=encode_consolidation_request(request),
            provenance=["sdk:brain_client:start_consolidation"],
        )
        with wrap_client_error("Brain", "StartConsolidation"):
            response = await self._stub.StartConsolidation(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_consolidation_run(ContextUnit.from_protobuf(response).payload)

    async def get_consolidation_run(self, run_id: UUID) -> ConsolidationRunExplanation | None:
        """Read one authorized run and its next action without causing work."""
        unit = ContextUnit(
            payload={"run_id": str(run_id)},
            provenance=["sdk:brain_client:get_consolidation_run"],
        )
        try:
            response = await self._stub.GetConsolidationRun(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.NOT_FOUND:
                return None
            with wrap_client_error("Brain", "GetConsolidationRun"):
                raise
        return decode_consolidation_run_explanation(ContextUnit.from_protobuf(response).payload)


__all__ = ("ConsolidationMixin",)
