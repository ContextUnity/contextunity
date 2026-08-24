"""Brain-private CellEdge policy, authority, and storage contracts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol
from uuid import UUID

from contextunity.core.cell_edges import (
    CELL_EDGE_MAX_ENTRYPOINTS,
    CELL_EDGE_MAX_TRAVERSAL_RESULTS,
    CellEdgeBatchResult,
    CellEdgeEvidenceRef,
    CellEdgeReviewInput,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    UuidCellEdgeEvidenceRef,
)
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import ScopePath
from pydantic import ConfigDict, Field

from contextunity.brain.search_cells import AuthorizedSearchScope

if TYPE_CHECKING:
    from contextunity.brain.graph_enrichment._models import DerivedDocumentGraphCellReceipt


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

    async def create_prepared_document_graph_cell_edges_in_transaction(
        self,
        *,
        transaction: object,
        prepared: PreparedDocumentGraphCellEdgeCommand,
        receipt: DerivedDocumentGraphCellReceipt,
    ) -> CellEdgeBatchResult:
        """Create prepared document-graph edges against canonical insertion results."""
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


class DocumentGraphCellEdgeAuthority(StrictPayloadModel):
    """Locked private source authority accepted only by graph publication."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    tenant_id: str = Field(min_length=1, max_length=128)
    principal_id: str = Field(min_length=1, max_length=256)
    user_id: str = Field(min_length=1, max_length=256)
    project_id: None = None
    source_id: UUID
    source_revision_id: UUID
    source_scope_path: ScopePath
    source_visibility: Literal["user", "tenant"]
    cell_visibility: Literal["private", "tenant"]
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class PreparedDocumentGraphCellEdgeMutation(StrictPayloadModel):
    """Frozen value-only projection of one canonical derived-graph mutation."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    command_id: UUID
    source_cell_id: UUID
    target_cell_id: UUID
    relation: Literal[CellRelation.RELATED_TO]
    weight: float = Field(ge=1.0, le=1.0)
    evidence_id: UUID

    def create_mutation(self) -> CreateCellEdgeMutation:
        """Return a fresh public-model projection without exposing prepared state."""
        return CreateCellEdgeMutation(
            command_id=self.command_id,
            source_cell_id=self.source_cell_id,
            target_cell_id=self.target_cell_id,
            relation=self.relation,
            weight=self.weight,
            evidence_refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=self.evidence_id),),
            review=CellEdgeReviewInput(review_state="not_required"),
        )


class PreparedDocumentGraphCellEdgeCommand(StrictPayloadModel):
    """Immutable document-graph command accepted before storage opens its transaction."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    authority: DocumentGraphCellEdgeAuthority
    mutations: tuple[PreparedDocumentGraphCellEdgeMutation, ...] = Field(
        min_length=1, max_length=1_024
    )

    @classmethod
    def from_preflight(
        cls,
        *,
        authority: DocumentGraphCellEdgeAuthority,
        request: CreateCellEdgesInput,
    ) -> "PreparedDocumentGraphCellEdgeCommand":
        """Deep-copy all mutable public inputs into frozen command values."""
        mutations: list[PreparedDocumentGraphCellEdgeMutation] = []
        for mutation in request.mutations:
            evidence = mutation.evidence_refs[0]
            if not isinstance(evidence, UuidCellEdgeEvidenceRef):
                raise ValueError("document graph preflight requires UUID Cell evidence")
            mutations.append(
                PreparedDocumentGraphCellEdgeMutation(
                    command_id=mutation.command_id,
                    source_cell_id=mutation.source_cell_id,
                    target_cell_id=mutation.target_cell_id,
                    relation=CellRelation.RELATED_TO,
                    weight=1.0,
                    evidence_id=evidence.id,
                )
            )
        return cls(
            authority=DocumentGraphCellEdgeAuthority.model_validate(authority.model_dump()),
            mutations=tuple(mutations),
        )

    @property
    def request(self) -> CreateCellEdgesInput:
        """Materialize a fresh public request without exposing frozen command values."""
        return CreateCellEdgesInput(
            tenant_id=self.authority.tenant_id,
            mutations=tuple(mutation.create_mutation() for mutation in self.mutations),
        )

    @property
    def endpoint_ids(self) -> frozenset[UUID]:
        """Return the canonical set that an insertion receipt must identify exactly."""
        return frozenset(
            endpoint
            for mutation in self.mutations
            for endpoint in (mutation.source_cell_id, mutation.target_cell_id)
        )
