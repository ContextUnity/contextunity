"""SDK surface for canonical curated Markdown Engrams."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import grpc
from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    FinalizeEngramConsolidationRequest,
    GetEngramOperationReceiptRequest,
    RecordEngramOperationAttemptRequest,
    decode_engram_operation_receipt,
    encode_finalize_engram_consolidation_request,
    encode_get_engram_operation_receipt_request,
    encode_record_engram_operation_attempt_request,
)
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
    decode_resolve_engrams_by_evidence_refs_result,
    encode_resolve_engrams_by_evidence_refs_request,
)
from contextunity.core.engram_sources import (
    EngramSourceEligibilityReceipt,
    EngramSourceEligibilityRequest,
    EngramSourceGrantReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SelectUserEngramSourcesReceipt,
    SelectUserEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
    TenantEngramAuthorityReceipt,
    decode_engram_source_eligibility_receipt,
    decode_engram_source_grant_receipt,
    decode_select_engram_sources_receipt,
    decode_select_user_engram_sources_receipt,
    decode_tenant_engram_authority_receipt,
    encode_engram_source_eligibility_request,
    encode_grant_engram_source_input,
    encode_revoke_engram_source_grant_input,
    encode_select_engram_sources_request,
    encode_select_user_engram_sources_request,
    encode_set_tenant_engram_authority_input,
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
    EngramAudience,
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
from contextunity.core.types import ContextUnitPayload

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

    async def set_tenant_engram_authority(
        self,
        request: SetTenantEngramAuthorityInput,
    ) -> TenantEngramAuthorityReceipt:
        """Set one tenant's explicit source-grant publisher through Brain CAS."""
        unit = ContextUnit(
            payload=encode_set_tenant_engram_authority_input(request),
            provenance=["sdk:brain_client:set_tenant_engram_authority"],
        )
        with wrap_client_error("Brain", "SetTenantEngramAuthority"):
            response = await self._stub.SetTenantEngramAuthority(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_tenant_engram_authority_receipt(ContextUnit.from_protobuf(response).payload)

    async def grant_engram_source(self, request: GrantEngramSourceInput) -> EngramSourceGrantReceipt:
        """Grant one exact current CellSource or CellEdge revision through Brain CAS."""
        unit = ContextUnit(
            payload=encode_grant_engram_source_input(request),
            provenance=["sdk:brain_client:grant_engram_source"],
        )
        with wrap_client_error("Brain", "GrantEngramSource"):
            response = await self._stub.GrantEngramSource(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_source_grant_receipt(ContextUnit.from_protobuf(response).payload)

    async def revoke_engram_source_grant(
        self,
        request: RevokeEngramSourceGrantInput,
    ) -> EngramSourceGrantReceipt:
        """Revoke one exact source grant through Brain CAS."""
        unit = ContextUnit(
            payload=encode_revoke_engram_source_grant_input(request),
            provenance=["sdk:brain_client:revoke_engram_source_grant"],
        )
        with wrap_client_error("Brain", "RevokeEngramSourceGrant"):
            response = await self._stub.RevokeEngramSourceGrant(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_source_grant_receipt(ContextUnit.from_protobuf(response).payload)

    async def select_engram_sources(self, request: SelectEngramSourcesRequest) -> SelectEngramSourcesReceipt:
        """Select current exact-granted sources for one Project or Tenant audience."""
        payload: ContextUnitPayload = encode_select_engram_sources_request(request)
        unit = ContextUnit(payload=payload, provenance=["sdk:brain_client:select_engram_sources"])
        with wrap_client_error("Brain", "SelectEngramSources"):
            response = await self._stub.SelectEngramSources(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_select_engram_sources_receipt(ContextUnit.from_protobuf(response).payload, request)

    async def check_engram_source_eligibility(
        self,
        request: EngramSourceEligibilityRequest,
        *,
        timeout_seconds: float | None = None,
    ) -> EngramSourceEligibilityReceipt:
        """Check one candidate's active grant without returning source metadata."""
        unit = ContextUnit(
            payload=encode_engram_source_eligibility_request(request),
            provenance=["sdk:brain_client:check_engram_source_eligibility"],
        )
        with wrap_client_error("Brain", "CheckEngramSourceEligibility"):
            response = await self._stub.CheckEngramSourceEligibility(
                unit.to_protobuf(self._cu_pb2),
                metadata=self._get_metadata(),
                timeout=timeout_seconds,
            )
        return decode_engram_source_eligibility_receipt(ContextUnit.from_protobuf(response).payload)

    async def select_user_engram_sources(
        self,
        request: SelectUserEngramSourcesRequest,
    ) -> SelectUserEngramSourcesReceipt:
        """Select current owner-authorized evidence for one exact User audience."""
        payload: ContextUnitPayload = encode_select_user_engram_sources_request(request)
        unit = ContextUnit(payload=payload, provenance=["sdk:brain_client:select_user_engram_sources"])
        with wrap_client_error("Brain", "SelectEngramSources"):
            response = await self._stub.SelectEngramSources(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_select_user_engram_sources_receipt(
            ContextUnit.from_protobuf(response).payload,
            request,
        )

    async def record_engram_operation_attempt(
        self,
        request: RecordEngramOperationAttemptRequest,
    ) -> EngramOperationReceipt:
        """Record or replay one service consolidation attempt."""
        unit = ContextUnit(
            payload=encode_record_engram_operation_attempt_request(request),
            provenance=["sdk:brain_client:record_engram_operation_attempt"],
        )
        with wrap_client_error("Brain", "RecordEngramOperationAttempt"):
            response = await self._stub.RecordEngramOperationAttempt(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_operation_receipt(ContextUnit.from_protobuf(response).payload)

    async def get_engram_operation_receipt(
        self,
        request: GetEngramOperationReceiptRequest,
    ) -> EngramOperationReceipt:
        """Read one exact-audience service operation receipt."""
        unit = ContextUnit(
            payload=encode_get_engram_operation_receipt_request(request),
            provenance=["sdk:brain_client:get_engram_operation_receipt"],
        )
        with wrap_client_error("Brain", "GetEngramOperationReceipt"):
            response = await self._stub.GetEngramOperationReceipt(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_operation_receipt(ContextUnit.from_protobuf(response).payload)

    async def finalize_engram_consolidation(
        self,
        request: FinalizeEngramConsolidationRequest,
    ) -> EngramOperationReceipt:
        """Finalize one service consolidation operation."""
        unit = ContextUnit(
            payload=encode_finalize_engram_consolidation_request(request),
            provenance=["sdk:brain_client:finalize_engram_consolidation"],
        )
        with wrap_client_error("Brain", "FinalizeEngramConsolidation"):
            response = await self._stub.FinalizeEngramConsolidation(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_operation_receipt(ContextUnit.from_protobuf(response).payload)

    async def propose_engram(self, proposal: ProposeEngramInput) -> EngramRecord:
        """Create or replay one review-required Engram draft."""
        unit = ContextUnit(
            payload=encode_propose_engram_input(proposal),
            provenance=["sdk:brain_client:propose_engram"],
        )
        with wrap_client_error("Brain", "ProposeEngram"):
            response = await self._stub.ProposeEngram(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_record(ContextUnit.from_protobuf(response).payload)

    async def get_engram(
        self,
        *,
        engram_id: str,
        scope: SearchScope,
        audience: EngramAudience | None = None,
    ) -> EngramRecord | None:
        """Read one current authorized Engram within the caller's scope."""
        payload: ContextUnitPayload = {
            "engram_id": engram_id,
            "scope": scope.model_dump(mode="json"),
        }
        if audience is not None:
            payload["audience"] = audience.model_dump(mode="json")
        unit = ContextUnit(
            payload=payload,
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
        unit = ContextUnit(
            payload=encode_engram_view_request(request),
            provenance=["sdk:brain_client:focus_engram_view"],
        )
        with wrap_client_error("Brain", "FocusEngramView"):
            response = await self._stub.FocusEngramView(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_view_focus_response(ContextUnit.from_protobuf(response).payload)

    async def expand_engram_view(self, request: ExpandEngramViewRequest) -> EngramViewExpandResponse:
        """Expand one declared closed evidence reference under complete pins."""
        unit = ContextUnit(
            payload=encode_engram_view_request(request),
            provenance=["sdk:brain_client:expand_engram_view"],
        )
        with wrap_client_error("Brain", "ExpandEngramView"):
            response = await self._stub.ExpandEngramView(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return decode_engram_view_expand_response(ContextUnit.from_protobuf(response).payload)

    async def get_engram_view_cells(self, request: GetEngramViewCellsRequest) -> EngramViewCellsResponse:
        """Return a bounded requested set of view cell references."""
        unit = ContextUnit(
            payload=encode_engram_view_request(request),
            provenance=["sdk:brain_client:get_engram_view_cells"],
        )
        with wrap_client_error("Brain", "GetEngramViewCells"):
            response = await self._stub.GetEngramViewCells(
                unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata()
            )
        return decode_engram_view_cells_response(ContextUnit.from_protobuf(response).payload)

    async def query_engrams(self, query: EngramQuery | None = None) -> AsyncIterator[EngramRecord]:
        """Stream one bounded page of current authorized Engrams."""
        request = query or EngramQuery()
        unit = ContextUnit(
            payload=request.model_dump(
                mode="json",
                exclude={"audience"} if request.audience is None else None,
            ),
            provenance=["sdk:brain_client:query_engrams"],
        )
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
