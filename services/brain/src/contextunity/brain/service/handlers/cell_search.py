"""Canonical semantic and hybrid BrainCell search handler."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import grpc
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_stream_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.models import ScopeMatch, ScopePolicyDecision
from contextunity.core.types import ContextUnitPayload, JsonDict
from pydantic import ValidationError

from ...core.config import get_core_config
from ...payloads import SearchCellsPayload
from ...storage.postgres.models import ScopePath
from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_token_for_read,
    validate_user_access,
)
from ..read_bulkhead import get_brain_read_bulkhead


async def _query_vector(*, service: BrainHandlerBase, text: str) -> list[float]:
    """Generate a vector only when the selected storage can consume it."""
    dimension = get_core_config().embeddings.dimension
    if not text or not service.storage.vector_backend_available():
        return [0.0] * dimension
    return await service.embedder.embed_query_async(text)


def _supports_scope_policy(payload: ContextUnitPayload) -> bool:
    """Return whether the caller negotiated the v1 policy response envelope."""
    return payload.get("scope_policy_capability") == "v1"


def _has_only_scope_validation_errors(error: ValidationError) -> bool:
    """Keep general SearchCells schema failures on canonical INVALID_ARGUMENT."""
    scope_fields = {"scope_path", "scope_match", "max_depth"}
    locations = [item.get("loc", ()) for item in error.errors()]
    return bool(locations) and all(
        location and location[0] in scope_fields for location in locations
    )


def _resolve_scope_policy(
    params: SearchCellsPayload,
) -> tuple[ScopeMatch, int | None, ScopePolicyDecision]:
    settings = get_core_config().scope_paths
    if not settings.enabled:
        return "descendants", None, "gate_off_legacy"
    if params.scope_path is None:
        if params.scope_match is not None or params.max_depth is not None:
            raise ValueError("scope policy requires scope_path")
        return "descendants", None, "applied"
    match: ScopeMatch = params.scope_match or "descendants"
    if match == "exact":
        if params.max_depth not in (None, 0):
            raise ValueError("exact scope policy requires max_depth 0")
        return match, 0, "applied"
    effective_depth = params.max_depth if params.max_depth is not None else settings.max_depth
    if effective_depth > settings.max_depth:
        raise ValueError("requested scope max_depth exceeds Brain policy")
    return match, effective_depth, "applied"


def _validate_documentation_read(
    *, token: ContextToken | None, tenant_id: str, params: SearchCellsPayload
) -> None:
    if tenant_id != "_doc":
        return
    if token is None or not token.has_permission(Permissions.DOCS_READ):
        raise SecurityError("documentation search requires docs:read")
    if params.source_types != ["documentation"]:
        raise SecurityError("documentation search requires the documentation source type")


def _policy_only_response(
    *,
    unit: ContextUnit,
    decision: ScopePolicyDecision,
    max_depth: int | None = None,
) -> contextunit_pb2.ContextUnit:
    return make_response(
        payload=JsonDict(
            {
                "scope_policy_only": True,
                "scope_policy_decision": decision,
                "scope_policy_max_depth": max_depth,
            }
        ),
        parent_unit=unit,
    )


@dataclass(frozen=True, slots=True)
class _PolicyRejection:
    decision: ScopePolicyDecision


def _parse_search_payload(
    unit: ContextUnit,
) -> tuple[SearchCellsPayload, bool] | _PolicyRejection:
    raw_payload = unit.payload or {}
    policy_capable = _supports_scope_policy(raw_payload)
    try:
        return SearchCellsPayload.model_validate(raw_payload), policy_capable
    except ValidationError as error:
        if policy_capable and _has_only_scope_validation_errors(error):
            return _PolicyRejection("invalid")
        raise


def _authorize_search(
    *,
    token: ContextToken | None,
    params: SearchCellsPayload,
    context: grpc.ServicerContext,
    policy_capable: bool,
) -> str | _PolicyRejection:
    try:
        tenant_id = resolve_tenant_id(token, params.tenant_id)
        validate_tenant_access(token, tenant_id, context)
        validate_user_access(token, params.user_id, context)
        _validate_documentation_read(token=token, tenant_id=tenant_id, params=params)
        return tenant_id
    except SecurityError:
        if policy_capable:
            return _PolicyRejection("denied")
        raise


def _resolve_requested_scope(
    params: SearchCellsPayload, *, policy_capable: bool
) -> tuple[ScopeMatch, int | None, ScopePolicyDecision] | _PolicyRejection:
    try:
        return _resolve_scope_policy(params)
    except ValueError:
        if policy_capable:
            return _PolicyRejection("invalid")
        raise


class CellSearchHandlersMixin(BrainHandlerBase):
    """Canonical ranked BrainCell retrieval RPC."""

    @grpc_stream_error_handler
    async def SearchCells(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.ServicerContext,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Run tenant-scoped semantic/hybrid BrainCell retrieval."""
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        parsed = _parse_search_payload(unit)
        if isinstance(parsed, _PolicyRejection):
            yield _policy_only_response(unit=unit, decision=parsed.decision)
            return
        params, policy_capable = parsed
        authorized = _authorize_search(
            token=token,
            params=params,
            context=context,
            policy_capable=policy_capable,
        )
        if isinstance(authorized, _PolicyRejection):
            yield _policy_only_response(unit=unit, decision=authorized.decision)
            return
        tenant_id = authorized
        resolved_scope = _resolve_requested_scope(params, policy_capable=policy_capable)
        if isinstance(resolved_scope, _PolicyRejection):
            yield _policy_only_response(unit=unit, decision=resolved_scope.decision)
            return
        scope_match, scope_max_depth, policy_decision = resolved_scope

        async with get_brain_read_bulkhead().acquire(tenant_id):
            results = await self.storage.hybrid_search(
                query_text=params.query_text,
                query_vec=await _query_vector(service=self, text=params.query_text),
                tenant_id=tenant_id,
                user_id=params.user_id,
                limit=params.limit,
                scope=ScopePath(path=params.scope_path) if params.scope_path is not None else None,
                scope_match=scope_match,
                max_depth=scope_max_depth,
                source_types=params.source_types if params.source_types else None,
                metadata_filter=params.metadata_filter,
            )
        emitted = False
        for result in results:
            if result.score < params.min_score:
                continue
            emitted = True
            node = result.node
            yield make_response(
                payload=JsonDict(
                    {
                        "id": node.id,
                        "tenant_id": node.tenant_id or tenant_id,
                        "cell_kind": node.cell_kind,
                        "content": node.content or "",
                        "score": result.score,
                        "vector_score": result.vector_score,
                        "text_score": result.text_score,
                        "source_type": node.source_type or "",
                        "source_ref": node.source_ref,
                        "scope_path": node.scope_path,
                        "scope_policy_decision": policy_decision,
                        "scope_policy_max_depth": scope_max_depth,
                        "content_hash": node.content_hash,
                        "confidence": node.confidence,
                        "visibility": node.visibility,
                        "metadata": node.metadata,
                    }
                ),
                parent_unit=unit,
            )
        if not emitted and policy_capable:
            yield _policy_only_response(
                unit=unit,
                decision=policy_decision,
                max_depth=scope_max_depth,
            )


__all__ = ["CellSearchHandlersMixin"]
