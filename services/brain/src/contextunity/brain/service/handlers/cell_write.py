"""Canonical BrainCell write, document-ingestion, and direct query handlers."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_source import (
    decode_cell_source_command_from_contextunit,
    decode_delete_cell_source_command,
    encode_cell_source_result,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler, grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.tenant_policy import canonical_cell_kind_for_tenant
from contextunity.core.tokens import LEGACY_TOKEN_ID_COMPAT_ENABLED, ContextToken, TokenKind
from contextunity.core.types import JsonDict

from ...core.exceptions import BrainCellNotFoundError, BrainValidationError
from ...payloads import GetCellPayload, QueryCellsPayload, UpsertCellPayload
from ...search_cells import (
    project_cell_kind,
    project_cell_source_type,
    project_cell_visibility,
)
from ...source_lifecycle import (
    cell_kind_for_command,
    cell_visibility_for_command,
)
from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_tenant_write_policy,
    validate_token_for_read,
    validate_token_for_write,
    validate_user_access,
)
from ..read_bulkhead import get_brain_read_bulkhead


def _resolved_source_producer(token: ContextToken | None, *, tenant_id: str) -> str:
    """Derive producer provenance only from verified token/service authority.

    A service token names its producer in the signed ``service:<identity>``
    provenance root. A kind-less legacy token names it in ``token_id`` while
    legacy ID compatibility is enabled. Every other token is ``manual``.
    """
    if token is None:
        return "manual"
    if tenant_id == "_doc" and token.has_permission(Permissions.DOCS_WRITE):
        return "documentation"
    identity = ""
    if token.token_kind is TokenKind.SERVICE:
        root = token.provenance[0] if token.provenance else ""
        if root.startswith("service:"):
            identity = root.removeprefix("service:")
    elif token.token_kind is None and LEGACY_TOKEN_ID_COMPAT_ENABLED:
        identity = token.token_id
    if identity == "router-brain-service":
        return "auto_extract"
    if identity == "worker-brain-service":
        return "synthesis"
    if identity.endswith("-brain-service"):
        return identity.removesuffix("-brain-service") or "manual"
    return "manual"


def _canonical_upsert_source_type(
    token: ContextToken | None,
    *,
    tenant_id: str,
    asserted_source_type: str | None,
) -> str | None:
    """Resolve standalone-Cell source ownership and verify its legacy assertion."""
    resolved = _resolved_source_producer(token, tenant_id=tenant_id)
    authoritative = None if resolved == "manual" else resolved
    expected_assertion = authoritative or "manual"
    if asserted_source_type not in {None, expected_assertion}:
        raise SecurityError(
            message="BrainCell source_type assertion does not match verified producer authority"
        )
    if authoritative is not None and asserted_source_type != authoritative:
        raise SecurityError(message="BrainCell producer must assert its canonical source_type")
    return authoritative


class CellWriteHandlersMixin(BrainHandlerBase):
    """Canonical BrainCell writes, document ingestion, and direct reads."""

    @grpc_error_handler
    async def IngestDocument(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Validate and atomically apply one complete canonical source revision."""
        unit = parse_unit(request)
        try:
            command = decode_cell_source_command_from_contextunit(unit.payload or {})
        except ValueError as error:
            raise BrainValidationError(message="Invalid Cell-source command payload") from error
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        tenant_id = resolve_tenant_id(token, command.subject.tenant_id)
        command = command.model_copy(
            update={"subject": command.subject.model_copy(update={"tenant_id": tenant_id})}
        )
        producer_source_type = _resolved_source_producer(token, tenant_id=tenant_id)
        visibility = cell_visibility_for_command(command)
        cell_kind = cell_kind_for_command(command)
        for record in command.records:
            validate_tenant_write_policy(
                token,
                tenant_id,
                context,
                content=record.search_text,
                cell_kind=cell_kind,
                source_type=producer_source_type,
                visibility=visibility,
            )
        validate_user_access(token, command.subject.user_id, context)
        result = await self.source_lifecycle_use_case.ingest(
            command=command,
            producer_source_type=producer_source_type,
        )
        return make_response(payload=encode_cell_source_result(result), parent_unit=unit)

    @grpc_error_handler
    async def UpsertCell(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Upsert one canonical BrainCell with content-hash idempotency."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        params = UpsertCellPayload.model_validate(unit.payload or {})
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        source_type = _canonical_upsert_source_type(
            token,
            tenant_id=tenant_id,
            asserted_source_type=params.source_type,
        )
        try:
            content_hash = canonical_braincell_content_hash(
                identity=braincell_identity_input(
                    source_type=source_type,
                    metadata=params.metadata,
                ),
                tenant_id=tenant_id,
                user_id=params.user_id,
                cell_kind=params.cell_kind,
                content=params.content,
            )
        except ValueError as exc:
            raise BrainValidationError(
                message="BrainCell identity input violates canonical source policy"
            ) from exc
        if params.content_hash is not None and params.content_hash != content_hash:
            raise BrainValidationError(
                message="BrainCell content_hash assertion does not match canonical identity"
            )
        validate_tenant_write_policy(
            token,
            tenant_id,
            context,
            content=params.content,
            cell_kind=params.cell_kind,
            source_type=source_type or "manual",
            visibility=params.visibility,
        )
        validate_user_access(token, params.user_id, context)
        result = await self.storage.upsert_cell(
            tenant_id=tenant_id,
            user_id=params.user_id,
            cell_kind=params.cell_kind,
            content=params.content,
            metadata=params.metadata,
            cell_id=params.cell_id,
            scope_path=params.scope_path,
            content_hash=content_hash,
            source_type=source_type,
            source_ref=params.source_ref,
            confidence=params.confidence,
            visibility=params.visibility,
        )
        return make_response(
            payload=JsonDict(
                {
                    "id": result.get("id"),
                    "tenant_id": result.get("tenant_id"),
                    "cell_kind": project_cell_kind(result.get("cell_kind")),
                    "source_type": project_cell_source_type(result.get("source_type")),
                    "scope_path": result.get("scope_path"),
                    "content_hash": result.get("content_hash"),
                    "confidence": result.get("confidence"),
                    "visibility": project_cell_visibility(result.get("visibility")),
                    "created_at": result.get("created_at"),
                    "updated_at": result.get("updated_at"),
                }
            ),
            parent_unit=unit,
        )

    @grpc_stream_error_handler
    async def QueryCells(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Query canonical BrainCells through bounded direct filters."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        params = QueryCellsPayload.model_validate(unit.payload or {})
        requested_tenant_id = params.tenant_id
        if requested_tenant_id is None and params.subject is not None:
            requested_tenant_id = params.subject.tenant_id
        tenant_id = resolve_tenant_id(token, requested_tenant_id)
        validate_tenant_access(token, tenant_id, context)
        validate_user_access(token, params.user_id, context)
        if params.subject is not None:
            if params.subject.tenant_id != tenant_id:
                raise SecurityError(
                    message="Cell subject tenant does not match the authorized query tenant"
                )
            validate_user_access(token, params.subject.user_id, context)
        async with get_brain_read_bulkhead().acquire(tenant_id):
            results = await self.storage.query_cells(
                tenant_id=tenant_id,
                query_text=params.query_text,
                cell_kind=params.cell_kind,
                source_type=params.source_type,
                scope_path=params.scope_path,
                metadata_filter=params.metadata_filter,
                limit=params.limit,
                offset=params.offset,
                user_id=params.user_id,
                subject=params.subject,
            )
        projected_results = [
            (
                result,
                project_cell_kind(result.get("cell_kind")),
                project_cell_source_type(result.get("source_type")),
                project_cell_visibility(result.get("visibility")),
            )
            for result in results
        ]
        for result, cell_kind, source_type, visibility in projected_results:
            yield make_response(
                payload=JsonDict(
                    {
                        "id": result.get("id"),
                        "tenant_id": result.get("tenant_id"),
                        "cell_kind": cell_kind,
                        "content": result.get("content"),
                        "metadata": result.get("metadata"),
                        "score": result.get("score"),
                        "source_type": source_type,
                        "source_ref": result.get("source_ref"),
                        "scope_path": result.get("scope_path"),
                        "content_hash": result.get("content_hash"),
                        "confidence": result.get("confidence"),
                        "visibility": visibility,
                    }
                ),
                parent_unit=unit,
            )

    @grpc_error_handler
    async def GetCell(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Get one canonical BrainCell by id."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        params = GetCellPayload.model_validate(unit.payload or {})
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(token, tenant_id, context)
        validate_user_access(token, params.user_id, context)
        result = await self.storage.get_cell(
            tenant_id=tenant_id,
            cell_id=params.cell_id,
            user_id=params.user_id,
        )
        if result is None:
            raise BrainCellNotFoundError(
                message="BrainCell not found",
                tenant_id=tenant_id,
                cell_id=params.cell_id,
            )
        result["cell_kind"] = project_cell_kind(result.get("cell_kind"))
        result["source_type"] = project_cell_source_type(result.get("source_type"))
        result["visibility"] = project_cell_visibility(result.get("visibility"))
        return make_response(payload=JsonDict(result), parent_unit=unit)

    @grpc_error_handler
    async def DeleteDocument(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Apply one exact source-head logical deletion through the aggregate owner."""
        unit = parse_unit(request)
        try:
            command = decode_delete_cell_source_command(unit.payload or {})
        except ValueError as error:
            raise BrainValidationError(message="Invalid Cell-source delete payload") from error
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        if command.purge:
            validate_token_for_write(
                unit, token, context, required_permission=Permissions.BRAIN_PURGE
            )
        tenant_id = resolve_tenant_id(token, command.subject.tenant_id)
        command = command.model_copy(
            update={"subject": command.subject.model_copy(update={"tenant_id": tenant_id})}
        )
        producer_source_type = _resolved_source_producer(token, tenant_id=tenant_id)
        validate_tenant_write_policy(
            token,
            tenant_id,
            context,
            cell_kind=canonical_cell_kind_for_tenant(tenant_id),
            source_type=producer_source_type,
            visibility="tenant",
        )
        validate_user_access(token, command.subject.user_id, context)
        result = await self.source_lifecycle_use_case.delete(
            command=command,
            producer_source_type=producer_source_type,
        )
        return make_response(payload=encode_cell_source_result(result), parent_unit=unit)


__all__ = ["CellWriteHandlersMixin"]
