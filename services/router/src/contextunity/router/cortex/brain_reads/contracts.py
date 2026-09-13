"""Closed contracts for Router-controlled Brain reads."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import TypeAlias

from contextunity.core.exceptions import ContextUnityError, SecurityError
from contextunity.core.sdk.conversation import ConversationRecord
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.sdk.types import (
    BrainReadDepth,
    BrainReadExecutionOutcome,
    BrainReadKind,
    GraphFirstRetrievalExplanationWire,
)
from contextunity.core.search_cells import SearchCellsResult, SearchScope
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound
from contextunity.core.types import JsonDict, JsonPrimitive


class BrainReadQueueFullError(ContextUnityError):
    code: str = "RESOURCE_EXHAUSTED"
    fault_class: str = "infra_fault"


class BrainReadDeadlineExceededError(ContextUnityError):
    code: str = "DEADLINE_EXCEEDED"
    fault_class: str = "infra_fault"


class BrainReadCoalescerFullError(ContextUnityError):
    code: str = "RESOURCE_EXHAUSTED"
    fault_class: str = "infra_fault"


class BrainReadEvidenceUnavailableError(ContextUnityError):
    code: str = "BRAIN_READ_EVIDENCE_UNAVAILABLE"
    fault_class: str = "infra_fault"


@dataclass(frozen=True, slots=True)
class BrainReadAuthority:
    """Verified authority dimensions that participate in exact identity."""

    tenant_id: str
    token_id: str
    principal_id: str
    user_id: str | None
    agent_id: str | None
    user_namespace: str
    effective_permissions: tuple[str, ...]
    allowed_tenants: tuple[str, ...]
    project_binding: str
    visibility_scope: str

    @classmethod
    def from_token(
        cls,
        *,
        token: ContextToken,
        tenant_id: str,
        visibility_scope: str,
    ) -> BrainReadAuthority:
        if not token.can_access_tenant(tenant_id):
            raise SecurityError("Brain-read tenant is outside verified token authority")
        permissions = tuple(sorted(token.effective_permissions))
        if not permissions:
            raise SecurityError("Brain-read authority has no effective permissions")
        if not visibility_scope:
            raise SecurityError("Brain-read visibility scope is required")
        binding = token.project_binding
        if isinstance(binding, ProjectBound):
            project_binding = f"project:{binding.project_id}"
        elif isinstance(binding, PlatformBound):
            project_binding = "platform"
        else:
            project_binding = "unbound"
        principal = token.agent_id or token.user_id or token.token_id
        return cls(
            tenant_id=tenant_id,
            token_id=token.token_id,
            principal_id=principal,
            user_id=token.user_id,
            agent_id=token.agent_id,
            user_namespace=token.user_namespace,
            effective_permissions=permissions,
            allowed_tenants=tuple(sorted(token.allowed_tenants)),
            project_binding=project_binding,
            visibility_scope=visibility_scope,
        )


@dataclass(frozen=True, slots=True)
class CellSearchRead:
    authority: BrainReadAuthority
    query_text: str
    limit: int
    source_types: tuple[str, ...]
    requested_depth: BrainReadDepth
    effective_depth: BrainReadDepth
    run_constraint: str
    scope: SearchScope
    request_schema_version: str = "contextunity.brain-read.cell-search/v2"


@dataclass(frozen=True, slots=True)
class MemoryRead:
    authority: BrainReadAuthority
    user_id: str
    query_text: str
    include_facts: bool
    include_conversation_history: bool
    facts_limit: int
    history_limit: int
    scope_path: str | None
    scope: SearchScope
    requested_depth: BrainReadDepth
    effective_depth: BrainReadDepth
    run_constraint: str
    graph_first_cache_key: str = "disabled"
    request_schema_version: str = "contextunity.brain-read.memory/v1"


@dataclass(frozen=True, slots=True)
class SynapseRead:
    authority: BrainReadAuthority
    action_type: str | None
    agent_id: str | None
    node_role: str | None
    status: str | None
    scope_path: str | None
    min_q: float
    limit: int
    requested_depth: BrainReadDepth
    effective_depth: BrainReadDepth
    run_constraint: str
    request_schema_version: str = "contextunity.brain-read.synapse/v1"


BrainReadRequest: TypeAlias = CellSearchRead | MemoryRead | SynapseRead


@dataclass(frozen=True, slots=True)
class MemoryResultSet:
    conversation_records: tuple[ConversationRecord, ...]
    facts: JsonDict
    engram_markdown: tuple[str, ...] = ()
    graph_first_explanation: GraphFirstRetrievalExplanationWire | None = None


@dataclass(frozen=True, slots=True)
class SynapseResultSet:
    values: tuple[SynapseRecord, ...]


BrainReadResult: TypeAlias = SearchCellsResult | MemoryResultSet | SynapseResultSet


def request_kind(request: BrainReadRequest) -> BrainReadKind:
    if isinstance(request, CellSearchRead):
        return "cell_search"
    if isinstance(request, MemoryRead):
        return "memory_read"
    return "synapse_query"


def _authority_wire(authority: BrainReadAuthority) -> dict[str, JsonPrimitive | list[str]]:
    return {
        "tenant_id": authority.tenant_id,
        "token_id": authority.token_id,
        "principal_id": authority.principal_id,
        "user_id": authority.user_id,
        "agent_id": authority.agent_id,
        "user_namespace": authority.user_namespace,
        "effective_permissions": list(authority.effective_permissions),
        "allowed_tenants": list(authority.allowed_tenants),
        "project_binding": authority.project_binding,
        "visibility_scope": authority.visibility_scope,
    }


def request_identity(request: BrainReadRequest) -> str:
    """Hash every authority and concrete query field; retain no raw query key."""
    common: dict[str, JsonPrimitive | list[str] | dict[str, JsonPrimitive | list[str]]] = {
        "authority": _authority_wire(request.authority),
        "kind": request_kind(request),
        "requested_depth": request.requested_depth,
        "effective_depth": request.effective_depth,
        "run_constraint": request.run_constraint,
        "request_schema_version": request.request_schema_version,
    }
    if isinstance(request, CellSearchRead):
        common.update(
            query_text=request.query_text,
            limit=request.limit,
            source_types=list(request.source_types),
            scope=request.scope.model_dump(mode="json"),
        )
    elif isinstance(request, MemoryRead):
        common.update(
            user_id=request.user_id,
            query_text=request.query_text,
            include_facts=request.include_facts,
            include_conversation_history=request.include_conversation_history,
            facts_limit=request.facts_limit,
            history_limit=request.history_limit,
            scope_path=request.scope_path,
            scope=request.scope.model_dump(mode="json"),
            graph_first_cache_key=request.graph_first_cache_key,
        )
    else:
        common.update(
            action_type=request.action_type,
            agent_id=request.agent_id,
            node_role=request.node_role,
            status=request.status,
            scope_path=request.scope_path,
            min_q=request.min_q,
            limit=request.limit,
        )
    encoded = json.dumps(common, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def with_effective_depth(request: BrainReadRequest, depth: BrainReadDepth) -> BrainReadRequest:
    """Return a concrete query whose limits reflect a shallower tier."""
    if isinstance(request, CellSearchRead):
        caps: dict[BrainReadDepth, int] = {
            "shallow": 3,
            "standard": 10,
            "deep": 25,
            "research": 100,
        }
        scope_caps: dict[BrainReadDepth, int] = {
            "shallow": 1,
            "standard": 2,
            "deep": 4,
            "research": 8,
        }
        scope = request.scope
        if scope.mode == "descendants":
            if scope.path is None or scope.max_depth is None:
                raise ValueError("invalid canonical descendant SearchScope")
            scope = SearchScope(
                mode="descendants",
                path=scope.path,
                max_depth=min(scope.max_depth, scope_caps[depth]),
            )
        return replace(
            request,
            effective_depth=depth,
            limit=min(request.limit, caps[depth]),
            scope=scope,
        )
    if isinstance(request, MemoryRead):
        fact_caps: dict[BrainReadDepth, int] = {
            "shallow": 10,
            "standard": 20,
            "deep": 50,
            "research": 100,
        }
        history_caps: dict[BrainReadDepth, int] = {
            "shallow": 1,
            "standard": 5,
            "deep": 10,
            "research": 50,
        }
        return replace(
            request,
            effective_depth=depth,
            facts_limit=min(request.facts_limit, fact_caps[depth]),
            history_limit=min(request.history_limit, history_caps[depth]),
        )
    caps = {"shallow": 1, "standard": 3, "deep": 10, "research": 50}
    return replace(request, effective_depth=depth, limit=min(request.limit, caps[depth]))


def depth_for_limit(limit: int, *, standard: int, deep: int) -> BrainReadDepth:
    if limit <= 3:
        return "shallow"
    if limit <= standard:
        return "standard"
    if limit <= deep:
        return "deep"
    return "research"


__all__ = [
    "BrainReadAuthority",
    "BrainReadCoalescerFullError",
    "BrainReadDeadlineExceededError",
    "BrainReadEvidenceUnavailableError",
    "BrainReadKind",
    "BrainReadExecutionOutcome",
    "BrainReadQueueFullError",
    "BrainReadRequest",
    "BrainReadResult",
    "CellSearchRead",
    "SearchCellsResult",
    "BrainReadDepth",
    "MemoryRead",
    "MemoryResultSet",
    "SynapseRead",
    "SynapseResultSet",
    "depth_for_limit",
    "request_identity",
    "request_kind",
    "with_effective_depth",
]
