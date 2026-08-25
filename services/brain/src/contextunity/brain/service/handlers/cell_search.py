"""Canonical semantic and hybrid BrainCell search handler."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Literal

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchCell, SearchCellsRequest, SearchScope
from contextunity.core.types import JsonDict

from contextunity.brain.search_cells import (
    InvalidSearchRequest,
    SearchCellsAuthority,
    SearchPermissionDenied,
)

from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_token_for_read,
)


def _scope_payload(scope: SearchScope) -> JsonDict:
    payload: JsonDict = {"mode": scope.mode}
    if scope.path is not None:
        payload["path"] = scope.path
    if scope.max_depth is not None:
        payload["max_depth"] = scope.max_depth
    return payload


def _cell_payload(cell: SearchCell) -> JsonDict:
    return {
        "kind": "cell",
        "cell": {
            "id": cell.id,
            "tenant_id": cell.tenant_id,
            "cell_kind": cell.cell_kind,
            "content": cell.content,
            "score": cell.score,
            "vector_score": cell.vector_score,
            "text_score": cell.text_score,
            "source_type": cell.source_type,
            "source_ref": cell.source_ref,
            "scope_path": cell.scope_path,
            "content_hash": cell.content_hash,
            "confidence": cell.confidence,
            "visibility": cell.visibility,
            "metadata": cell.metadata,
        },
    }


def _summary_payload(
    *,
    decision: Literal["applied", "gate_off"],
    scope: SearchScope | None = None,
    ranking_mode: Literal["semantic", "lexical"] | None = None,
    degraded_reason: str | None = None,
) -> JsonDict:
    summary: JsonDict = {"decision": decision}
    if scope is not None:
        summary["effective_scope"] = _scope_payload(scope)
    if ranking_mode is not None:
        summary["ranking_mode"] = ranking_mode
    if degraded_reason is not None:
        summary["degraded_reason"] = degraded_reason
    return {"kind": "summary", "summary": summary}


class CellSearchHandlersMixin(BrainHandlerBase):
    """Thin gRPC adapter for the single Brain-owned SearchCells use case."""

    @grpc_stream_error_handler
    async def SearchCells(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Validate transport identity and encode one strict result stream."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(
            unit,
            token,
            context,
            required_permission=Permissions.BRAIN_READ,
        )
        params = SearchCellsRequest.model_validate(unit.payload)
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(token, tenant_id, context)
        if token is None:
            raise SecurityError("verified token required")
        authority = SearchCellsAuthority(
            tenant_id=tenant_id,
            principal_id=token.token_id,
            user_id=token.user_id,
            effective_permissions=tuple(sorted(token.effective_permissions)),
        )
        try:
            result = await self.search_cells_use_case.execute(authority, params)
        except SearchPermissionDenied as exc:
            raise SecurityError(str(exc)) from exc
        except InvalidSearchRequest as exc:
            raise ValueError(str(exc)) from exc

        for cell in result.cells:
            yield make_response(payload=_cell_payload(cell), parent_unit=unit)
        yield make_response(
            payload=_summary_payload(
                decision=result.summary.decision,
                scope=result.summary.effective_scope,
                ranking_mode=result.summary.ranking_mode,
                degraded_reason=result.summary.degraded_reason,
            ),
            parent_unit=unit,
        )


__all__ = ["CellSearchHandlersMixin"]
