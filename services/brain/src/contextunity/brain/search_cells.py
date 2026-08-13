"""Brain-private authority and use case for canonical SearchCells."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Literal, Protocol

from contextunity.core.auth_posture import (
    AuthRuntimePosture,
    resolve_auth_runtime_posture,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import (
    SEARCH_SCOPE_MAX_DEPTH,
    CellKind,
    CellVisibility,
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsRequest,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
    SourceType,
    validate_cell_kind,
    validate_cell_visibility,
    validate_source_type,
)
from pydantic import BaseModel, ConfigDict, Field

from contextunity.brain.core.config.main import BrainConfig
from contextunity.brain.core.exceptions import BrainCellDataContractError, EmbeddingError
from contextunity.brain.service.embeddings import Embedder
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres.models import ScopePath as StorageScopePath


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
    max_descendant_depth: int = Field(
        default=8,
        ge=1,
        le=SEARCH_SCOPE_MAX_DEPTH,
    )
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


class SearchEmbeddingResult(BaseModel):
    """One query vector plus authoritative ranking degradation metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    vector: tuple[float, ...]
    ranking_mode: Literal["semantic", "lexical"]
    degraded_reason: str | None = None


class SearchCellsBulkhead(Protocol):
    """Minimal tenant-scoped read bulkhead port."""

    def acquire(self, tenant_id: str) -> AbstractAsyncContextManager[None]: ...


def project_cell_kind(value: object) -> CellKind:
    """Validate persisted kind at the shared Brain read-projection seam."""
    if not isinstance(value, str):
        raise BrainCellDataContractError("storage returned invalid cell kind")
    try:
        return validate_cell_kind(value)
    except ValueError as exc:
        raise BrainCellDataContractError("storage returned invalid cell kind") from exc


def project_cell_source_type(value: object) -> SourceType:
    """Require a canonical persisted source type at the public boundary."""
    if not isinstance(value, str):
        raise BrainCellDataContractError("storage returned invalid cell source type")
    try:
        return validate_source_type(value)
    except ValueError as exc:
        raise BrainCellDataContractError("storage returned invalid cell source type") from exc


def project_cell_visibility(value: object) -> CellVisibility:
    """Validate persisted visibility at the shared Brain read-projection seam."""
    if not isinstance(value, str):
        raise BrainCellDataContractError("storage returned invalid cell visibility")
    try:
        return validate_cell_visibility(value)
    except ValueError as exc:
        raise BrainCellDataContractError("storage returned invalid cell visibility") from exc


def _metadata_filter_payload(value: SearchCellsMetadataFilter) -> dict[str, str]:
    payload: dict[str, str] = {}
    if value.service is not None:
        payload["service"] = value.service
    return payload


class BrainSearchCellsStore:
    """Adapt the existing backend implementations to the closed storage port."""

    def __init__(self, storage: BrainStorageProtocol) -> None:
        self.storage = storage

    async def search_cells(
        self,
        *,
        query: SearchCellsStorageQuery,
        authorized_scope: AuthorizedSearchScope,
    ) -> tuple[SearchCell, ...]:
        scope = authorized_scope.scope
        storage_scope = StorageScopePath(path=scope.path) if scope.path is not None else None
        scope_match: Literal["exact", "descendants"] = (
            "exact" if scope.mode == "exact" else "descendants"
        )
        max_depth = 0 if scope.mode == "exact" else scope.max_depth
        results = await self.storage.hybrid_search(
            query_text=query.query_text,
            query_vec=list(query.query_vector),
            tenant_id=authorized_scope.tenant_id,
            user_id=authorized_scope.user_id,
            candidate_k=100,
            limit=100,
            scope=storage_scope,
            scope_match=scope_match,
            max_depth=max_depth,
            cell_kinds=list(query.cell_kinds) if query.cell_kinds else None,
            source_types=list(query.source_types) if query.source_types else None,
            metadata_filter=_metadata_filter_payload(query.metadata_filter),
            source_key_prefix=query.metadata_filter.source_key_prefix,
            current_only=True,
            vector_weight=0.8 if query.ranking_mode == "semantic" else 0.0,
            text_weight=0.2 if query.ranking_mode == "semantic" else 1.0,
        )
        current_ids = await self.storage.current_cell_ids(
            tenant_id=authorized_scope.tenant_id,
            cell_ids=tuple(result.node.id for result in results),
        )
        cells: list[SearchCell] = []
        for result in results:
            node = result.node
            if node.id not in current_ids:
                continue
            cells.append(
                SearchCell(
                    id=node.id,
                    tenant_id=node.tenant_id or authorized_scope.tenant_id,
                    cell_kind=project_cell_kind(node.cell_kind),
                    content=node.content or "",
                    score=result.score,
                    vector_score=result.vector_score,
                    text_score=result.text_score,
                    source_type=project_cell_source_type(node.source_type),
                    source_ref=node.source_ref,
                    scope_path=node.scope_path,
                    content_hash=node.content_hash,
                    confidence=node.confidence,
                    visibility=project_cell_visibility(node.visibility),
                    metadata=node.metadata,
                )
            )
            if len(cells) == query.limit:
                break
        return tuple(cells)


class VectorBackendCapability(Protocol):
    """Minimal storage capability needed by the embedding adapter."""

    def vector_backend_available(self) -> bool: ...


class QueryEmbedder(Protocol):
    """Minimal configured embedder capability used by SearchCells."""

    async def embed_query_async(self, text: str) -> list[float]: ...


class BrainSearchCellsEmbedder:
    """Adapt the configured embedder while preserving backend capability behavior."""

    def __init__(
        self,
        *,
        storage: VectorBackendCapability,
        embedder: QueryEmbedder,
        dimension: int,
        runtime_available: bool = True,
    ) -> None:
        self.storage = storage
        self.embedder = embedder
        self.dimension = dimension
        self.runtime_available = runtime_available

    async def embed(self, query_text: str) -> SearchEmbeddingResult:
        if not self.storage.vector_backend_available():
            return SearchEmbeddingResult(
                vector=(0.0,) * self.dimension,
                ranking_mode="lexical",
                degraded_reason="vector_backend_unavailable",
            )
        if not self.runtime_available:
            return SearchEmbeddingResult(
                vector=(0.0,) * self.dimension,
                ranking_mode="lexical",
                degraded_reason="embedding_runtime_unavailable",
            )
        try:
            vector = tuple(await self.embedder.embed_query_async(query_text))
        except EmbeddingError:
            return SearchEmbeddingResult(
                vector=(0.0,) * self.dimension,
                ranking_mode="lexical",
                degraded_reason="embedding_provider_unavailable",
            )
        return SearchEmbeddingResult(vector=vector, ranking_mode="semantic")


def build_search_cells_use_case(
    *,
    storage: BrainStorageProtocol,
    embedder: Embedder,
    bulkhead: SearchCellsBulkhead,
    config: BrainConfig,
    embedding_runtime_available: bool = True,
) -> "SearchCellsUseCase":
    """Build the sole use case from resolved immutable service dependencies."""
    posture = resolve_auth_runtime_posture(
        local_mode=config.local_mode,
        shield_enabled=bool(config.shield_url),
    )
    return SearchCellsUseCase(
        store=BrainSearchCellsStore(storage),
        embedder=BrainSearchCellsEmbedder(
            storage=storage,
            embedder=embedder,
            dimension=config.embeddings.dimension,
            runtime_available=embedding_runtime_available,
        ),
        bulkhead=bulkhead,
        settings=SearchCellsPolicySettings(
            enabled=config.search_cells.enabled,
            max_descendant_depth=config.search_cells.max_descendant_depth,
            runtime_posture=posture,
        ),
    )


class SearchCellsUseCase:
    """Single Brain-owned canonical SearchCells application use case."""

    def __init__(
        self,
        *,
        store: SearchCellsStore,
        embedder: SearchCellsEmbedder,
        bulkhead: SearchCellsBulkhead,
        settings: SearchCellsPolicySettings,
        authorizer: SearchCellsAuthorizer | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.bulkhead = bulkhead
        self.settings = settings
        self.authorizer = authorizer or SearchCellsAuthorizer()

    async def execute(
        self,
        authority: SearchCellsAuthority,
        request: SearchCellsRequest,
    ) -> SearchCellsResult:
        """Authorize before gate and I/O, then return one strict aggregate."""
        authorized_scope = self.authorizer.authorize_request(
            authority=authority,
            request=request,
            settings=self.settings,
        )
        if not self.settings.enabled:
            return SearchCellsResult(
                cells=(),
                summary=SearchCellsSummary(decision="gate_off"),
            )
        async with self.bulkhead.acquire(authority.tenant_id):
            embedding = await self.embedder.embed(request.query_text)
            cells = await self.store.search_cells(
                query=SearchCellsStorageQuery(
                    query_text=request.query_text,
                    query_vector=(embedding.vector if embedding.ranking_mode == "semantic" else ()),
                    ranking_mode=embedding.ranking_mode,
                    cell_kinds=request.cell_kinds,
                    source_types=request.source_types,
                    metadata_filter=request.metadata_filter,
                    limit=request.limit,
                ),
                authorized_scope=authorized_scope,
            )
        if any(cell.tenant_id != authorized_scope.tenant_id for cell in cells):
            raise SearchPermissionDenied("storage_returned_cross_tenant_cell")
        return SearchCellsResult(
            cells=cells,
            summary=SearchCellsSummary(
                decision="applied",
                effective_scope=authorized_scope.scope,
                ranking_mode=embedding.ranking_mode,
                degraded_reason=embedding.degraded_reason,
            ),
        )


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
    "SearchCellsUseCase",
    "project_cell_source_type",
    "SearchPermissionDenied",
]
