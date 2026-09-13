"""Private authority and storage contracts for canonical SearchCells."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Literal, Protocol

from contextunity.core.auth_posture import AuthRuntimePosture
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import (
    SEARCH_SCOPE_MAX_DEPTH,
    CellKind,
    RetrievalStrategy,
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsRequest,
    SearchScope,
    SourceType,
)
from pydantic import BaseModel, ConfigDict, Field


class SearchCellsAuthority(StrictPayloadModel):
    """Verified identity and permissions bound to one selected tenant."""

    tenant_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=256)
    user_id: str | None = Field(default=None, min_length=1, max_length=256)
    effective_permissions: tuple[str, ...]


class AuthorizedSearchScope(StrictPayloadModel):
    """Private storage capability produced only by the Brain authorizer."""

    tenant_id: str
    principal_id: str
    user_id: str | None
    effective_permissions: tuple[str, ...]
    scope: SearchScope


class SearchCellsPolicySettings(StrictPayloadModel):
    """Immutable resolved policy inputs for one use-case instance."""

    enabled: bool = True
    max_descendant_depth: int = Field(default=8, ge=1, le=SEARCH_SCOPE_MAX_DEPTH)
    runtime_posture: AuthRuntimePosture


class InvalidSearchRequest(Exception):
    """Raised when a valid public shape exceeds Brain policy bounds."""


class SearchPermissionDenied(Exception):
    """Raised when verified authority does not cover the selected search."""


class SearchCellsAuthorizer:
    """Resolve public scope plus verified identity into one storage capability."""

    def authorize_scope(
        self,
        *,
        authority: SearchCellsAuthority,
        tenant_id: str,
        scope: SearchScope,
        settings: SearchCellsPolicySettings,
    ) -> AuthorizedSearchScope:
        """Mint the sole private search-scope capability for a verified caller."""
        if authority.tenant_id != tenant_id:
            raise SearchPermissionDenied("selected_tenant_mismatch")
        if Permissions.BRAIN_READ not in authority.effective_permissions:
            raise SearchPermissionDenied("brain_read_required")
        if authority.tenant_id == "_test" and not settings.runtime_posture.is_local:
            raise SearchPermissionDenied("test_tenant_denied")
        if (
            authority.tenant_id == "_doc"
            and Permissions.DOCS_READ not in authority.effective_permissions
        ):
            raise SearchPermissionDenied("docs_read_required")
        if scope.mode == "descendants":
            if scope.max_depth is None:
                raise InvalidSearchRequest("descendant_depth_required")
            if scope.max_depth > settings.max_descendant_depth:
                raise InvalidSearchRequest("descendant_depth_exceeds_brain_cap")
        return AuthorizedSearchScope(
            tenant_id=authority.tenant_id,
            principal_id=authority.principal_id,
            user_id=authority.user_id,
            effective_permissions=authority.effective_permissions,
            scope=scope,
        )

    def authorize_request(
        self,
        *,
        authority: SearchCellsAuthority,
        request: SearchCellsRequest,
        settings: SearchCellsPolicySettings,
    ) -> AuthorizedSearchScope:
        """Authorize tenant, docs/test policy, and descendant depth without clamping."""
        if authority.tenant_id == "_doc":
            if request.source_types != ("documentation",):
                raise SearchPermissionDenied("documentation_source_required")
            if request.cell_kinds != ("documentation",):
                raise SearchPermissionDenied("documentation_kind_required")
        return self.authorize_scope(
            authority=authority,
            tenant_id=request.tenant_id,
            scope=request.scope,
            settings=settings,
        )


class SearchCellsStorageQuery(StrictPayloadModel):
    """Closed non-authority query values accepted by the storage port."""

    query_text: str
    query_vector: tuple[float, ...]
    ranking_mode: Literal["semantic", "lexical"] = "semantic"
    cell_kinds: tuple[CellKind, ...]
    source_types: tuple[SourceType, ...]
    metadata_filter: SearchCellsMetadataFilter
    limit: int
    retrieval_strategy: RetrievalStrategy = "semantic"


class SearchEmbeddingResult(BaseModel):
    """One query vector plus authoritative ranking degradation metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    vector: tuple[float, ...]
    ranking_mode: Literal["semantic", "lexical"]
    degraded_reason: str | None = None


class SearchCellsStore(Protocol):
    """Closed Brain storage port requiring an authorized scope capability."""

    async def search_cells(
        self,
        *,
        query: SearchCellsStorageQuery,
        authorized_scope: AuthorizedSearchScope,
    ) -> tuple[SearchCell, ...]: ...


class SearchCellsEmbedder(Protocol):
    """Minimal embedding port for canonical retrieval."""

    async def embed(self, query_text: str) -> "SearchEmbeddingResult": ...


class SearchCellsBulkhead(Protocol):
    """Minimal tenant-scoped read bulkhead port."""

    def acquire(self, tenant_id: str) -> AbstractAsyncContextManager[None]: ...


__all__ = [
    "AuthorizedSearchScope",
    "InvalidSearchRequest",
    "SearchCellsAuthority",
    "SearchCellsAuthorizer",
    "SearchCellsBulkhead",
    "SearchCellsEmbedder",
    "SearchCellsPolicySettings",
    "SearchCellsStorageQuery",
    "SearchCellsStore",
    "SearchEmbeddingResult",
    "SearchPermissionDenied",
]
