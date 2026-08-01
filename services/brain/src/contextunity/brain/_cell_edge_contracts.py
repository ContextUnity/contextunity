"""Brain-private CellEdge policy, authority, and storage contracts."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from contextunity.core.cell_edges import (
    CELL_EDGE_MAX_ENTRYPOINTS,
    CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.sdk.types import StrictPayloadModel
from pydantic import Field

from contextunity.brain.search_cells import AuthorizedSearchScope


class CellEdgePolicySettings(StrictPayloadModel):
    """Resolved operator policy captured once by the Brain service."""

    enabled: bool = False
    allowed_relations: tuple[CellRelation, ...] = tuple(CellRelation)
    max_batch_size: int = Field(default=100, ge=1, le=1_000)
    max_hops: int = Field(default=5, ge=1, le=5)
    max_entrypoints: int = Field(
        default=CELL_EDGE_MAX_ENTRYPOINTS, ge=1, le=CELL_EDGE_MAX_ENTRYPOINTS
    )
    max_results: int = Field(
        default=CELL_EDGE_MAX_TRAVERSAL_RESULTS,
        ge=1,
        le=CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    )
    max_evidence_refs: int = Field(default=64, ge=1, le=64)


class CellEdgeStoragePort(Protocol):
    """Closed Brain-private port implemented by both persistence backends."""

    async def validate_cell_edge_evidence(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        refs: tuple[CellEdgeEvidenceRef, ...],
    ) -> bool:
        """Return one non-oracular validity bit for every evidence reference."""
        ...

    async def validate_cell_edge_endpoints(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        endpoint_pairs: tuple[tuple[UUID, UUID], ...],
    ) -> tuple[bool, ...]:
        """Return one non-oracular visibility bit for each endpoint pair."""
        ...

    async def validate_cell_edge_revision_targets(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        edge_ids: tuple[UUID, ...],
    ) -> tuple[bool, ...]:
        """Return one non-oracular edge-and-endpoint visibility bit per edge."""
        ...

    async def create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        """Atomically create validated logical heads and initial revisions."""
        ...

    async def revise_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: ReviseCellEdgesInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellEdgeBatchResult:
        """Atomically append revisions only for relations allowed at commit time."""
        ...

    async def traverse_cell_graph(
        self,
        *,
        authorized_scope: AuthorizedSearchScope,
        project_id: str | None,
        request: TraverseCellGraphInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellGraphTraversal:
        """Return only tenant/scope-authorized current topology."""
        ...


class CellEdgeAuthority(StrictPayloadModel):
    """Verified request identity after token/project binding."""

    tenant_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=256)
    user_id: str | None = Field(default=None, min_length=1, max_length=256)
    project_id: str | None = Field(default=None, min_length=1, max_length=256)
