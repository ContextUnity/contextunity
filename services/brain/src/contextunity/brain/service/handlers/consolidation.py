"""Public ContextUnit handlers for Brain-owned consolidation run status."""

from __future__ import annotations

from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.consolidation import (
    decode_consolidation_request,
    encode_consolidation_run,
    encode_consolidation_run_explanation,
)
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import StrictPayloadModel

from contextunity.brain.core.exceptions import BrainCellNotFoundError, BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject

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


class _GetConsolidationRunPayload(StrictPayloadModel):
    """Closed identity of one owner-authorized consolidation run read."""

    run_id: UUID


class ConsolidationHandlersMixin(BrainHandlerBase):
    """Keep public run transport and fresh subject authorization at the edge."""

    @grpc_error_handler
    async def StartConsolidation(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Create or resume a durable owner-bound run after write/admin checks."""
        unit = parse_unit(request)
        try:
            consolidation_request = decode_consolidation_request(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError(
                "StartConsolidation payload violates the canonical contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        validate_token_for_write(unit, token, context, required_permission=Permissions.ADMIN_WRITE)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context, operation="write", record_kind="engram")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        run = await self.consolidation_coordinator.start(
            subject=subject,
            request=consolidation_request,
        )
        return make_response(payload=encode_consolidation_run(run), parent_unit=unit)

    @grpc_error_handler
    async def GetConsolidationRun(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        """Read one run only; this method never polls, dispatches, or curates."""
        unit = parse_unit(request)
        try:
            payload = _GetConsolidationRunPayload.model_validate(unit.payload or {})
        except ValueError as exc:
            raise BrainValidationError("GetConsolidationRun requires run_id") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        explanation = await self.consolidation_coordinator.get(
            subject=subject,
            run_id=payload.run_id,
        )
        if explanation is None:
            raise BrainCellNotFoundError(message="Consolidation run not found")
        return make_response(
            payload=encode_consolidation_run_explanation(explanation), parent_unit=unit
        )


__all__ = ("ConsolidationHandlersMixin",)
