"""Closed private contracts for revision-bound document graph enrichment."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from typing import Literal, Self
from uuid import UUID

from contextunity.core.cell_edges import CellEdgeReviewInput, CellRelation, UuidCellEdgeEvidenceRef
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import CellKind, CellVisibility, ScopePath
from pydantic import ConfigDict, Field, field_validator, model_validator

from ._canonical import canonical_json_bytes
from .errors import GraphEnrichmentErrorCode

GRAPH_ENRICHMENT_EXTRACTOR_ID = "document_graph/v1"
GRAPH_ENRICHMENT_MAX_NODES = 256
GRAPH_ENRICHMENT_MAX_EDGES = 1_024
GRAPH_ENRICHMENT_MAX_BATCH_BYTES = 1_048_576
GRAPH_ENRICHMENT_MAX_LEASE_TTL_SECONDS = 300
GRAPH_ENRICHMENT_MAX_CONCURRENCY = 4
GRAPH_ENRICHMENT_MAX_RETRIES = 3
GRAPH_ENRICHMENT_MAX_ATTEMPTS = GRAPH_ENRICHMENT_MAX_RETRIES + 1

type SourceVisibility = Literal["user", "tenant"]
type GraphEnrichmentJobState = Literal[
    "queued", "claimed", "publishing", "published", "skipped", "failed"
]
type GraphEnrichmentTransitionState = Literal["queued", "publishing", "skipped", "failed"]
type GraphEnrichmentLeasedState = Literal["claimed", "publishing"]
type GraphSourceOwnerEligibility = Literal["ownerless", "eligible", "invalid"]


def graph_source_owner_eligibility(owner: str | None) -> GraphSourceOwnerEligibility:
    """Classify whether a source owner may trigger graph work."""
    if owner is None:
        return "ownerless"
    if not owner or owner != owner.strip() or "*" in owner:
        return "invalid"
    normalized = owner.casefold()
    if (
        normalized in {"system", "project"}
        or normalized.startswith("system:")
        or normalized.startswith("project:")
    ):
        return "invalid"
    return "eligible"


def has_concrete_graph_source_owner(owner: str | None) -> bool:
    """Return whether a source owner can safely authorize graph publication."""
    return graph_source_owner_eligibility(owner) == "eligible"


def has_concrete_graph_tenant(tenant_id: str) -> bool:
    """Return whether a tenant identity can address graph-job storage."""
    if not tenant_id or tenant_id != tenant_id.strip() or "*" in tenant_id:
        return False
    normalized = tenant_id.casefold()
    return not (
        normalized in {"system", "project"}
        or normalized.startswith("system:")
        or normalized.startswith("project:")
    )


def document_graph_batch_canonical_bytes(
    *,
    tenant_id: str,
    source_id: UUID,
    source_revision_id: UUID,
    snapshot_digest: str,
    nodes: tuple[DerivedDocumentGraphNode, ...],
    edges: tuple[DerivedDocumentGraphEdge, ...],
) -> bytes:
    """Return the v1 batch bytes before its derived byte-count field is added."""
    return canonical_json_bytes(
        {
            "tenant_id": tenant_id,
            "source_id": str(source_id),
            "source_revision_id": str(source_revision_id),
            "snapshot_digest": snapshot_digest,
            "extractor_id": GRAPH_ENRICHMENT_EXTRACTOR_ID,
            "nodes": [node.model_dump(mode="json") for node in nodes],
            "edges": [edge.model_dump(mode="json") for edge in edges],
        }
    )


class _DocumentGraphModel(StrictPayloadModel):
    """Private immutable model with a closed input schema."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class SnapshotMember(_DocumentGraphModel):
    """One exact lifecycle manifest member in persisted ordinal order."""

    ordinal: int = Field(ge=0)
    record_key: str = Field(min_length=1, max_length=65_536)
    content: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_cell_id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_label: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_locator: str | None = Field(default=None, min_length=1, max_length=8_192)
    reference_anchor: str | None = Field(default=None, min_length=1, max_length=4_096)
    scope_path: ScopePath
    source_visibility: SourceVisibility

    @model_validator(mode="after")
    def validate_integrity(self) -> Self:
        if sha256(self.content.encode("utf-8")).hexdigest() != self.content_hash:
            raise ValueError("snapshot member content_hash must match UTF-8 content")
        if self.reference_anchor is not None:
            if self.reference_locator is None or self.reference_anchor.startswith("#"):
                raise ValueError("snapshot member reference_anchor requires a locator without '#'")
        return self


class ImmutableSourceRevisionSnapshot(_DocumentGraphModel):
    """Locked source revision and its canonical manifest projection."""

    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    source_owner_user_id: str | None = Field(default=None, min_length=1, max_length=128)
    source_visibility: SourceVisibility
    scope_path: ScopePath
    manifest_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    members: tuple[SnapshotMember, ...] = Field(min_length=1, max_length=GRAPH_ENRICHMENT_MAX_NODES)

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.model_dump(mode="json"))

    def snapshot_digest(self) -> str:
        return sha256(self.canonical_bytes()).hexdigest()

    @model_validator(mode="after")
    def validate_members(self) -> Self:
        if self.source_visibility == "user" and self.source_owner_user_id is None:
            raise ValueError("user-visible snapshots require a source owner")
        if tuple(member.ordinal for member in self.members) != tuple(range(len(self.members))):
            raise ValueError("snapshot member ordinals must be contiguous and ordered")
        record_keys = tuple(member.record_key for member in self.members)
        if len(set(record_keys)) != len(record_keys):
            raise ValueError("snapshot member record_key values must be unique")
        if any(
            member.scope_path != self.scope_path
            or member.source_visibility != self.source_visibility
            for member in self.members
        ):
            raise ValueError("snapshot members must match source scope and visibility")
        return self


class DerivedDocumentGraphNode(_DocumentGraphModel):
    """Closed derived Cell descriptor for one immutable snapshot member."""

    source_local_node_key: str = Field(pattern=r"^r:[0-9a-f]{64}$")
    cell_id: UUID
    cell_kind: CellKind
    content: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_label: str | None = Field(default=None, min_length=1, max_length=4_096)
    reference_locator: str | None = Field(default=None, min_length=1, max_length=8_192)
    reference_anchor: str | None = Field(default=None, min_length=1, max_length=4_096)
    scope_path: ScopePath
    visibility: CellVisibility
    confidence: float = Field(default=1.0, ge=1.0, le=1.0)
    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    record_key: str = Field(min_length=1, max_length=65_536)
    manifest_cell_id: UUID
    extractor_id: Literal["document_graph/v1"] = GRAPH_ENRICHMENT_EXTRACTOR_ID


class DerivedDocumentGraphEdge(_DocumentGraphModel):
    """Closed adjacent source-local edge descriptor."""

    command_id: UUID
    source_local_node_key: str = Field(pattern=r"^r:[0-9a-f]{64}$")
    target_local_node_key: str = Field(pattern=r"^r:[0-9a-f]{64}$")
    relation: CellRelation = CellRelation.RELATED_TO
    weight: float = Field(default=1.0, ge=1.0, le=1.0)
    evidence_ref: UuidCellEdgeEvidenceRef
    review: CellEdgeReviewInput

    @model_validator(mode="after")
    def validate_contract(self) -> Self:
        if self.source_local_node_key == self.target_local_node_key:
            raise ValueError("derived graph edges require distinct nodes")
        if self.relation is not CellRelation.RELATED_TO:
            raise ValueError("derived graph edges require RELATED_TO")
        if self.evidence_ref.kind != "brain_cell":
            raise ValueError("derived graph edges require manifest Cell evidence")
        if self.review.review_state != "not_required" or self.review.review_ref is not None:
            raise ValueError("derived graph edges require not_required review")
        return self


class DerivedDocumentGraphBatch(_DocumentGraphModel):
    """Complete deterministic extractor output for one exact snapshot."""

    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    extractor_id: Literal["document_graph/v1"] = GRAPH_ENRICHMENT_EXTRACTOR_ID
    nodes: tuple[DerivedDocumentGraphNode, ...] = Field(
        min_length=1, max_length=GRAPH_ENRICHMENT_MAX_NODES
    )
    edges: tuple[DerivedDocumentGraphEdge, ...] = Field(max_length=GRAPH_ENRICHMENT_MAX_EDGES)
    batch_bytes: int = Field(ge=1, le=GRAPH_ENRICHMENT_MAX_BATCH_BYTES)

    def canonical_bytes(self) -> bytes:
        return document_graph_batch_canonical_bytes(
            tenant_id=self.tenant_id,
            source_id=self.source_id,
            source_revision_id=self.source_revision_id,
            snapshot_digest=self.snapshot_digest,
            nodes=self.nodes,
            edges=self.edges,
        )

    def batch_digest(self) -> str:
        return sha256(self.canonical_bytes()).hexdigest()

    @model_validator(mode="after")
    def validate_canonical_shape(self) -> Self:
        node_keys = tuple(node.source_local_node_key for node in self.nodes)
        if node_keys != tuple(sorted(node_keys)) or len(set(node_keys)) != len(node_keys):
            raise ValueError("derived graph nodes must be uniquely sorted")
        edge_keys = tuple(
            (edge.source_local_node_key, edge.target_local_node_key, edge.relation.value)
            for edge in self.edges
        )
        if edge_keys != tuple(sorted(edge_keys)) or len(set(edge_keys)) != len(edge_keys):
            raise ValueError("derived graph edges must be uniquely sorted")
        if any(
            edge.source_local_node_key not in node_keys
            or edge.target_local_node_key not in node_keys
            for edge in self.edges
        ):
            raise ValueError("derived graph edges must reference batch nodes")
        if self.batch_bytes != len(self.canonical_bytes()):
            raise ValueError("derived graph batch_bytes must equal canonical byte length")
        return self


class DerivedDocumentGraphCellReceiptItem(_DocumentGraphModel):
    """One exact Cell identity returned by canonical derived-cell insertion."""

    cell_id: UUID
    record_key: str = Field(min_length=1, max_length=65_536)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class DerivedDocumentGraphCellReceipt(_DocumentGraphModel):
    """Immutable persisted Cell receipt consumed by the publication edge seam."""

    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    cells: tuple[DerivedDocumentGraphCellReceiptItem, ...] = Field(
        min_length=1, max_length=GRAPH_ENRICHMENT_MAX_NODES
    )

    @model_validator(mode="after")
    def validate_exact_cells(self) -> Self:
        if len({item.cell_id for item in self.cells}) != len(self.cells):
            raise ValueError("derived Cell receipt IDs must be unique")
        if len({item.record_key for item in self.cells}) != len(self.cells):
            raise ValueError("derived Cell receipt record keys must be unique")
        return self


class GraphEnrichmentRequest(_DocumentGraphModel):
    """Private enqueue request bound to one immutable snapshot."""

    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    operation_id: UUID
    extractor_id: Literal["document_graph/v1"] = GRAPH_ENRICHMENT_EXTRACTOR_ID
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def graph_enrichment_semantic_commitment_bytes(*, request: GraphEnrichmentRequest) -> bytes:
    """Return the exact JCS commitment for a durable enqueue identity."""
    return canonical_json_bytes(
        {
            "extractor_id": request.extractor_id,
            "snapshot_digest": request.snapshot_digest,
            "source_id": str(request.source_id),
            "source_revision_id": str(request.source_revision_id),
            "tenant_id": request.tenant_id,
        }
    )


def graph_enrichment_semantic_digest(*, request: GraphEnrichmentRequest) -> str:
    """Bind durable identity to the fixed extractor and exact snapshot."""
    return sha256(graph_enrichment_semantic_commitment_bytes(request=request)).hexdigest()


class GraphEnrichmentJobRef(_DocumentGraphModel):
    """Private durable semantic identity for a graph-enrichment job."""

    job_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    extractor_id: Literal["document_graph/v1"] = GRAPH_ENRICHMENT_EXTRACTOR_ID
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    semantic_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def has_valid_graph_enrichment_semantic_identity(ref: GraphEnrichmentJobRef) -> bool:
    """Validate that a durable job receipt names its own semantic commitment."""
    return (
        ref.semantic_digest
        == sha256(
            canonical_json_bytes(
                {
                    "extractor_id": ref.extractor_id,
                    "snapshot_digest": ref.snapshot_digest,
                    "source_id": str(ref.source_id),
                    "source_revision_id": str(ref.source_revision_id),
                    "tenant_id": ref.tenant_id,
                }
            )
        ).hexdigest()
    )


class GraphEnrichmentJob(_DocumentGraphModel):
    """Private fenced state for a single exact source snapshot."""

    ref: GraphEnrichmentJobRef
    operation_id: UUID
    state: GraphEnrichmentJobState
    retry_limit: int = Field(ge=0, le=GRAPH_ENRICHMENT_MAX_RETRIES)
    attempt: int = Field(default=0, ge=0, le=GRAPH_ENRICHMENT_MAX_ATTEMPTS)
    lease_epoch: int = Field(default=0, ge=0)
    claimant_id: str | None = Field(default=None, min_length=1, max_length=256)
    lease_expires_at: datetime | None = None
    error_code: GraphEnrichmentErrorCode | None = None

    @model_validator(mode="after")
    def validate_state_shape(self) -> Self:
        claimed = self.state in {"claimed", "publishing"}
        if claimed != (self.claimant_id is not None and self.lease_expires_at is not None):
            raise ValueError("claimed graph states require a complete lease fence")
        if claimed and self.lease_epoch < 1:
            raise ValueError("claimed graph states require a positive lease epoch")
        if self.state == "failed" and self.error_code is None:
            raise ValueError("failed graph jobs require an error code")
        return self


class GraphEnrichmentLease(_DocumentGraphModel):
    """Private claimant fence for one graph-enrichment job."""

    job_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    source_id: UUID
    source_revision_id: UUID
    state: GraphEnrichmentLeasedState
    lease_epoch: int = Field(ge=1)
    claimant_id: str = Field(min_length=1, max_length=256)
    expires_at: datetime


class GraphEnrichmentClaim(_DocumentGraphModel):
    """One claimed job and its exact lease fence."""

    job: GraphEnrichmentJob
    lease: GraphEnrichmentLease


class GraphEnrichmentTransition(_DocumentGraphModel):
    """One lease-fenced terminal or publication progress transition."""

    tenant_id: str = Field(min_length=1, max_length=128)
    job_id: UUID
    expected_state: GraphEnrichmentLeasedState
    claimant_id: str = Field(min_length=1, max_length=256)
    lease_epoch: int = Field(ge=1)
    state: GraphEnrichmentTransitionState
    error_code: GraphEnrichmentErrorCode | None = None

    @field_validator("state", mode="before")
    @classmethod
    def reject_published_state(cls, value: object) -> object:
        if value == "published":
            raise ValueError("graph publication transaction owns the published state")
        return value

    @model_validator(mode="after")
    def validate_error_shape(self) -> Self:
        failed = self.state == "failed"
        if failed != (self.error_code is not None):
            raise ValueError("only failed transitions carry an error code")
        if self.state == "publishing" and self.expected_state != "claimed":
            raise ValueError("publishing transitions require a claimed job")
        return self
