"""ContextUnit adapters for the canonical curated Engram API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.engrams import (
    EngramQuery,
    decode_engram_command,
    decode_propose_engram_input,
    encode_engram_record,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler, grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload

from contextunity.brain.core.exceptions import BrainCellNotFoundError, BrainValidationError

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


def _actor(token: ContextToken | None) -> tuple[str, str]:
    if not isinstance(token, ContextToken):
        raise SecurityError("Engram access requires an authenticated ContextToken")
    user_id = token.user_id
    binding = token.project_binding
    if not isinstance(user_id, str) or not user_id:
        raise SecurityError("Engram curation requires a user-bound token")
    if not isinstance(binding, ProjectBound):
        raise SecurityError("Engram curation requires a project-bound token")
    return user_id, binding.project_id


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
        user_id, project_id = _actor(token)
        record = await self.engram_curator.propose_engram(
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
        user_id, project_id = _actor(token)
        record = await self.engram_curator.curate_engram_candidate(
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
        user_id, project_id = _actor(token)
        record = await self.engram_curator.get_engram(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=str(payload.engram_id),
            scope=payload.scope,
        )
        if record is None:
            raise BrainCellNotFoundError(message="Engram not found")
        return make_response(payload=encode_engram_record(record), parent_unit=unit)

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
        user_id, project_id = _actor(token)
        records = await self.engram_curator.query_engrams(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            query=query,
        )
        for record in records:
            yield make_response(payload=encode_engram_record(record), parent_unit=unit)


__all__ = ("EngramHandlersMixin",)
