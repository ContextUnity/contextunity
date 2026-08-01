"""Canonical CellEdge ContextUnit handlers owned by Brain policy."""

from __future__ import annotations

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeCodecError,
    CellEdgeFaultCode,
    decode_create_cell_edges,
    decode_revise_cell_edges,
    decode_traverse_cell_graph,
    encode_create_cell_edges_result,
    encode_revise_cell_edges_result,
    encode_traverse_cell_graph_result,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound

from contextunity.brain.cell_edges import CellEdgeAuthority
from contextunity.brain.core import get_core_config
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.search_cells import (
    InvalidSearchRequest,
    SearchCellsAuthority,
    SearchPermissionDenied,
)
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter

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


def _authority(token: object, tenant_id: str) -> CellEdgeAuthority:
    token_id = getattr(token, "token_id", None)
    if not isinstance(token_id, str) or not token_id:
        raise SecurityError("verified token required")
    user_id = getattr(token, "user_id", None)
    binding = getattr(token, "project_binding", None)
    return CellEdgeAuthority(
        tenant_id=tenant_id,
        principal_id=token_id,
        user_id=user_id if isinstance(user_id, str) else None,
        project_id=binding.project_id if isinstance(binding, ProjectBound) else None,
    )


class CellEdgeHandlersMixin(BrainHandlerBase):
    """Thin gRPC adapters for the Brain-owned revisioned CellEdge use case."""

    def _udb_reporter(self) -> BrainUdbReporter:
        return BrainUdbReporter(
            application=UdbApplication(storage=self.storage, enabled=get_core_config().udb.enabled)
        )

    async def _report_rejected_mutations(
        self,
        *,
        authority: CellEdgeAuthority,
        command_ids: tuple[str, ...],
        result: CellEdgeBatchResult,
    ) -> None:
        """Persist only actionable public rejection references through Brain-local UDB."""
        reporter = self._udb_reporter()
        for item in result.items:
            if (
                item.fault is None
                or item.fault.code is CellEdgeFaultCode.BATCH_ABORTED
                or item.input_index >= len(command_ids)
            ):
                continue
            await reporter.report_cell_edge_rejection(
                tenant_id=authority.tenant_id,
                command_id=command_ids[item.input_index],
                fault_code=item.fault.code,
            )

    @grpc_error_handler
    async def CreateCellEdges(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Decode exactly once, authorize the tenant selector, then create atomically."""
        unit = parse_unit(request)
        try:
            params = decode_create_cell_edges(unit.payload or {})
        except CellEdgeCodecError as exc:
            raise BrainValidationError(
                "CellEdge payload violates the canonical v1 contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(
            token, tenant_id, context, operation="write", record_kind="cell_edge"
        )
        authority = _authority(token, tenant_id)
        result = await self.cell_edge_use_case.create(
            authority=authority,
            request=params,
        )
        if result.decision == "rejected":
            await self._report_rejected_mutations(
                authority=authority,
                command_ids=tuple(str(mutation.command_id) for mutation in params.mutations),
                result=result,
            )
        return make_response(payload=encode_create_cell_edges_result(result), parent_unit=unit)

    @grpc_error_handler
    async def ReviseCellEdges(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Decode exactly once, authorize the tenant selector, then revise atomically."""
        unit = parse_unit(request)
        try:
            params = decode_revise_cell_edges(unit.payload or {})
        except CellEdgeCodecError as exc:
            raise BrainValidationError(
                "CellEdge payload violates the canonical v1 contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context, required_permission=Permissions.BRAIN_WRITE)
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(
            token, tenant_id, context, operation="write", record_kind="cell_edge"
        )
        authority = _authority(token, tenant_id)
        result = await self.cell_edge_use_case.revise(
            authority=authority,
            request=params,
        )
        if result.decision == "rejected":
            await self._report_rejected_mutations(
                authority=authority,
                command_ids=tuple(str(mutation.command_id) for mutation in params.mutations),
                result=result,
            )
        return make_response(payload=encode_revise_cell_edges_result(result), parent_unit=unit)

    @grpc_error_handler
    async def TraverseCellGraph(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> contextunit_pb2.ContextUnit:
        """Return only current authorized topology; no Cell content is projected."""
        unit = parse_unit(request)
        try:
            params = decode_traverse_cell_graph(unit.payload or {})
        except CellEdgeCodecError as exc:
            raise BrainValidationError(
                "CellEdge payload violates the canonical v1 contract"
            ) from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(token, tenant_id, context)
        authority = _authority(token, tenant_id)
        try:
            authorized_scope = self.search_cells_use_case.authorizer.authorize_scope(
                authority=SearchCellsAuthority(
                    tenant_id=authority.tenant_id,
                    principal_id=authority.principal_id,
                    user_id=authority.user_id,
                    effective_permissions=tuple(
                        sorted(getattr(token, "effective_permissions", ()))
                    ),
                ),
                tenant_id=tenant_id,
                scope=params.scope,
                settings=self.search_cells_use_case.settings,
            )
            result = await self.cell_edge_use_case.traverse(
                authority=authority,
                authorized_scope=authorized_scope,
                request=params,
            )
        except SearchPermissionDenied as exc:
            raise SecurityError(str(exc)) from exc
        except InvalidSearchRequest as exc:
            raise BrainValidationError(str(exc)) from exc
        return make_response(payload=encode_traverse_cell_graph_result(result), parent_unit=unit)


__all__ = ["CellEdgeHandlersMixin"]
