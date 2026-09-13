"""ContextUnit adapters for the canonical curated Engram API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.engram_resolution import (
    decode_resolve_engrams_by_evidence_refs_request,
    encode_resolve_engrams_by_evidence_refs_result,
)
from contextunity.core.engram_view import (
    EngramViewCellsResponse,
    EngramViewExpandResponse,
    EngramViewFocusResponse,
    EngramViewIndex,
    EngramViewRequest,
    EngramViewResponse,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
    GetEngramViewCellsRequest,
    encode_engram_view_response,
)
from contextunity.core.engrams import (
    EngramQuery,
    EngramRecord,
    decode_engram_command,
    decode_propose_engram_input,
    encode_engram_record,
)
from contextunity.core.grpc_errors import grpc_error_handler, grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload

from contextunity.brain.core.exceptions import BrainCellNotFoundError, BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view_sources import (
    materialize_engram_view_cells,
    materialize_engram_view_source,
)

from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_token_for_read,
    validate_token_for_write,
)


def _normalize_struct_integer(payload: ContextUnitPayload, field: str) -> ContextUnitPayload:
    """Restore an integral protobuf Struct number before strict model validation."""
    value = payload.get(field)
    if isinstance(value, float) and value.is_integer():
        return {**payload, field: int(value)}
    return payload


class _GetEngramPayload(StrictPayloadModel):
    """Strict identity and caller scope for one authorized Engram read."""

    engram_id: UUID
    scope: SearchScope


@dataclass(frozen=True)
class _AuthorizedEngramViewRead:
    """Read authorization retained for canonical source materialization."""

    view: EngramViewIndex
    record: EngramRecord
    tenant_id: str
    user_id: str
    project_id: str
    scope: SearchScope


class EngramHandlersMixin(BrainHandlerBase):
    """Keep transport decoding and identity binding outside the curator."""

    @grpc_error_handler
    async def ProposeEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Create a draft only after verified write/admin authorization."""
        unit = parse_unit(request)
        try:
            proposal = decode_propose_engram_input(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("Engram proposal violates the canonical contract") from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.propose_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            proposal=proposal,
        )
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def CurateEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        unit = parse_unit(request)
        try:
            command = decode_engram_command(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError("Engram payload violates the canonical contract") from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.curate_engram_candidate(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
        )
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def GetEngram(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        unit = parse_unit(request)
        try:
            payload = _GetEngramPayload.model_validate(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("GetEngram requires engram_id and scope") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        record = await self.engram_curator.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=str(payload.engram_id),
            scope=payload.scope,
        )
        if record is None:
            raise BrainCellNotFoundError(message="Engram not found")
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

    @grpc_error_handler
    async def ResolveEngramsByEvidenceRefs(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Resolve exact evidence only after binding all authority to the verified token."""
        unit = parse_unit(request)
        try:
            payload = decode_resolve_engrams_by_evidence_refs_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "ResolveEngramsByEvidenceRefs payload violates the canonical contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        result = await self.engram_curator.resolve_engrams_by_evidence_refs(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        return make_response(
            payload=encode_resolve_engrams_by_evidence_refs_result(result), parent_unit=unit
        )

    @grpc_error_handler
    async def GetEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only a valid exact-pinned view under the normal read boundary."""
        unit = parse_unit(request)
        try:
            payload = EngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError("GetEngramView requires complete parent pins") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        view = await self.engram_curator.get_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        if view is None:
            raise BrainCellNotFoundError(message="Engram View not found")
        return make_response(
            payload=encode_engram_view_response(EngramViewResponse(view=view)), parent_unit=unit
        )

    @grpc_error_handler
    async def FocusEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return one bounded addressable view line after complete pin validation."""
        unit = parse_unit(request)
        try:
            payload = FocusEngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "FocusEngramView requires a complete pinned line request"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        line = next(
            (item for item in authorized.view.lines if item.line_id == payload.line_id), None
        )
        if line is None:
            raise BrainCellNotFoundError(message="Engram View line not found")
        return make_response(
            payload=EngramViewFocusResponse(line=line).model_dump(mode="json"), parent_unit=unit
        )

    @grpc_error_handler
    async def ExpandEngramView(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Expand a declared closed reference without exposing open source metadata."""
        unit = parse_unit(request)
        try:
            payload = ExpandEngramViewRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "ExpandEngramView requires a complete pinned reference request"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        source = await materialize_engram_view_source(
            storage=self.storage,
            tenant_id=authorized.tenant_id,
            user_id=authorized.user_id,
            project_id=authorized.project_id,
            scope=authorized.scope,
            record=authorized.record,
            view=authorized.view,
            reference=payload.reference,
        )
        if source is None:
            raise BrainCellNotFoundError(message="Engram View source not found")
        return make_response(
            payload=EngramViewExpandResponse(reference=payload.reference, source=source).model_dump(
                mode="json"
            ),
            parent_unit=unit,
        )

    @grpc_error_handler
    async def GetEngramViewCells(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Return only requested declared BrainCell references after a pinned view read."""
        unit = parse_unit(request)
        try:
            payload = GetEngramViewCellsRequest.model_validate(
                _normalize_struct_integer(unit.payload or {}, "expected_revision")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "GetEngramViewCells requires complete pinned cell ids"
            ) from exc
        authorized = await self._authorized_view(unit, context, payload)
        cells = await materialize_engram_view_cells(
            storage=self.storage,
            tenant_id=authorized.tenant_id,
            user_id=authorized.user_id,
            project_id=authorized.project_id,
            scope=authorized.scope,
            record=authorized.record,
            view=authorized.view,
            cell_ids=payload.cell_ids,
        )
        if cells is None:
            raise BrainCellNotFoundError(message="Engram View cell source not found")
        return make_response(
            payload=EngramViewCellsResponse(cells=tuple(cells)).model_dump(mode="json"),
            parent_unit=unit,
        )

    async def _authorized_view(
        self, unit: ContextUnit, context: grpc.ServicerContext, payload: EngramViewRequest
    ) -> _AuthorizedEngramViewRead:
        """Apply the read token and tenant gate shared by view operations."""
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        authorized = await self.engram_curator.get_authorized_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=payload,
        )
        if authorized is None:
            raise BrainCellNotFoundError(message="Engram View not found")
        return _AuthorizedEngramViewRead(
            view=authorized.view,
            record=authorized.record,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            scope=payload.scope,
        )

    @grpc_stream_error_handler
    async def QueryEngrams(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        unit = parse_unit(request)
        try:
            query = EngramQuery.model_validate(
                _normalize_struct_integer(unit.payload or {}, "limit")
            )
        except ValueError as exc:
            raise BrainValidationError(
                "QueryEngrams payload violates the canonical contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        records = await self.engram_curator.query_engrams(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            query=query,
        )
        for record in records:
            yield make_response(payload=encode_engram_record(record), parent_unit=unit)


__all__ = ("EngramHandlersMixin",)
