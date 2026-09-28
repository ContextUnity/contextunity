"""Strict CellEdge domain and wire-payload models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Literal, Self
from uuid import UUID

from contextunity.core.sdk.execution_trace_artifacts import ExecutionTraceArtifactRef
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import CellKind, CellVisibility, ScopePath, SearchScope, SourceType
from pydantic import ConfigDict, Field, model_validator

CELL_EDGE_FORMAT_VERSION = "contextunity.celledge/v1"
CELL_EDGE_MAX_ENTRYPOINTS = 1_000
CELL_EDGE_MAX_TRAVERSAL_RESULTS = 1_000
WIRE_MAGIC = b"CUCE\x01"
MAX_WIRE_BYTES = 262_144
MAX_WIRE_DEPTH = 32
MAX_WIRE_ITEMS = 4_096
CELL_EDGE_BASE64_TAG = "base64:"
MAX_TAGGED_WIRE_LENGTH = len(CELL_EDGE_BASE64_TAG) + 4 * ((MAX_WIRE_BYTES + 2) // 3)


class CellRelation(str, Enum):
    """Closed semantic relation vocabulary for logical CellEdges."""

    CAUSES = "CAUSES"
    LEADS_TO = "LEADS_TO"
    ENABLES = "ENABLES"
    REQUIRES = "REQUIRES"
    SUPPORTS = "SUPPORTS"
    OPPOSES = "OPPOSES"
    PREVENTS = "PREVENTS"
    RESULTS_IN = "RESULTS_IN"
    IS_A = "IS_A"
    IS_PART_OF = "IS_PART_OF"
    INCLUDES = "INCLUDES"
    EXAMPLE_OF = "EXAMPLE_OF"
    APPLIES_TO = "APPLIES_TO"
    IS_ABOUT = "IS_ABOUT"
    RELATED_TO = "RELATED_TO"


class CellEdgeFaultCode(str, Enum):
    UNAVAILABLE = "unavailable"
    PERMISSION_DENIED = "permission_denied"
    POLICY_FAULT = "policy_fault"
    ENDPOINT_NOT_VISIBLE = "endpoint_not_visible"
    SCOPE_VIOLATION = "scope_violation"
    INVALID_RELATION = "invalid_relation"
    BUDGET_EXCEEDED = "budget_exceeded"
    INVALID_EVIDENCE_REF = "invalid_evidence_ref"
    LOGICAL_EDGE_EXISTS = "logical_edge_exists"
    DUPLICATE_MUTATION = "duplicate_mutation"
    BATCH_ABORTED = "batch_aborted"
    REVISION_CONFLICT = "revision_conflict"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    INVALID_PAYLOAD = "invalid_payload"
    BACKEND_UNAVAILABLE = "backend_unavailable"


class UuidCellEdgeEvidenceRef(StrictPayloadModel):
    """Evidence reference whose owner has one tenant-local UUID."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal[
        "brain_cell",
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
    ]
    id: UUID


class ExecutionTraceArtifactCellEdgeEvidenceRef(StrictPayloadModel):
    """Raw-content-free trace artifact evidence reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["execution_trace_artifact"]
    artifact_ref: ExecutionTraceArtifactRef


type CellEdgeEvidenceRef = Annotated[
    UuidCellEdgeEvidenceRef | ExecutionTraceArtifactCellEdgeEvidenceRef,
    Field(discriminator="kind"),
]


class CellEdgeReviewInput(StrictPayloadModel):
    """Complete review state stored in every immutable revision."""

    review_state: Literal["not_required", "reviewed"]
    review_ref: CellEdgeEvidenceRef | None = None

    @model_validator(mode="after")
    def validate_review_ref(self) -> Self:
        if (self.review_state == "reviewed") != (self.review_ref is not None):
            raise ValueError("reviewed requires review_ref; not_required forbids it")
        return self


class CreateCellEdgeMutation(StrictPayloadModel):
    """One new logical CellEdge; identity and initial revision are Brain-minted."""

    operation: Literal["create"] = "create"
    command_id: UUID
    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: float = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[CellEdgeEvidenceRef, ...] = Field(max_length=64)
    review: CellEdgeReviewInput

    @model_validator(mode="after")
    def validate_contradiction(self) -> Self:
        if self.relation is CellRelation.OPPOSES and (not self.evidence_refs or self.review.review_state != "reviewed"):
            raise ValueError("OPPOSES requires evidence and reviewed state")
        return self


class ReviseCellEdgeMutation(StrictPayloadModel):
    """One complete successor snapshot for an existing logical CellEdge."""

    operation: Literal["revise"] = "revise"
    command_id: UUID
    edge_id: UUID
    expected_revision_id: UUID
    weight: float = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[CellEdgeEvidenceRef, ...] = Field(max_length=64)
    review: CellEdgeReviewInput


class CreateCellEdgesInput(StrictPayloadModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    mutations: tuple[CreateCellEdgeMutation, ...] = Field(min_length=1)


class ReviseCellEdgesInput(StrictPayloadModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    mutations: tuple[ReviseCellEdgeMutation, ...] = Field(min_length=1)


class TraverseCellGraphInput(StrictPayloadModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    entrypoint_ids: tuple[UUID, ...] = Field(min_length=1, max_length=CELL_EDGE_MAX_ENTRYPOINTS)
    relations: tuple[CellRelation, ...] = ()
    scope: SearchScope
    max_hops: int = Field(ge=1, le=5)
    limit: int = Field(ge=1, le=CELL_EDGE_MAX_TRAVERSAL_RESULTS)

    @model_validator(mode="after")
    def validate_unique_selectors(self) -> Self:
        if len(set(self.entrypoint_ids)) != len(self.entrypoint_ids):
            raise ValueError("entrypoint_ids must not contain duplicates")
        if len(set(self.relations)) != len(self.relations):
            raise ValueError("relations must not contain duplicates")
        return self


class CellEdgeFault(StrictPayloadModel):
    code: CellEdgeFaultCode


class CellEdgeProjection(StrictPayloadModel):
    tenant_id: str = Field(min_length=1, max_length=128)
    edge_id: UUID
    revision_id: UUID
    revision_number: int = Field(ge=1)
    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: float = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[CellEdgeEvidenceRef, ...]
    review: CellEdgeReviewInput
    origin: Literal["api", "ingestion", "migration"]
    created_at: datetime
    updated_at: datetime


class CellEdgeRevisionContent(StrictPayloadModel):
    """The immutable semantic state hashed by each persisted revision."""

    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: float = Field(ge=0.0, le=1.0)
    evidence_refs: tuple[CellEdgeEvidenceRef, ...]
    review: CellEdgeReviewInput
    origin: Literal["api", "ingestion", "migration"]

    @model_validator(mode="after")
    def validate_contradiction(self) -> Self:
        if self.relation is CellRelation.OPPOSES and (not self.evidence_refs or self.review.review_state != "reviewed"):
            raise ValueError("OPPOSES requires evidence and reviewed state")
        return self


class CellEdgeRevisionRef(StrictPayloadModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["cell_edge_revision"] = Field(default="cell_edge_revision", max_length=32)
    edge_id: UUID
    revision_id: UUID
    content_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class CellEdgeBatchItem(StrictPayloadModel):
    input_index: int = Field(ge=0)
    status: Literal["created", "revised", "no_change", "rejected"]
    edge: CellEdgeProjection | None = None
    fault: CellEdgeFault | None = None

    @model_validator(mode="after")
    def validate_status_shape(self) -> Self:
        rejected = self.status == "rejected"
        if rejected != (self.edge is None) or rejected != (self.fault is not None):
            raise ValueError("batch item status does not match edge/fault fields")
        return self


class CellEdgeBatchResult(StrictPayloadModel):
    decision: Literal["applied", "rejected"]
    items: tuple[CellEdgeBatchItem, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        if sorted(item.input_index for item in self.items) != list(range(len(self.items))):
            raise ValueError("batch input indexes must be unique and contiguous")
        rejected = tuple(item.status == "rejected" for item in self.items)
        if (self.decision == "rejected" and not all(rejected)) or (self.decision == "applied" and any(rejected)):
            raise ValueError("batch items must be all applied or all rejected")
        return self


class CellGraphNode(StrictPayloadModel):
    cell_id: UUID
    cell_kind: CellKind
    scope_path: ScopePath | None
    source_type: SourceType
    visibility: CellVisibility
    display_label: str | None = Field(default=None, max_length=256)


class CellGraphEdge(StrictPayloadModel):
    """Topology-only traversal edge with exact current-revision provenance."""

    edge_id: UUID
    revision_id: UUID
    content_hash: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    source_cell_id: UUID
    target_cell_id: UUID
    relation: CellRelation
    weight: float = Field(ge=0.0, le=1.0)
    depth: int = Field(ge=1)
    evidence_refs: tuple[CellEdgeEvidenceRef, ...]
    review: CellEdgeReviewInput
    origin: Literal["api", "ingestion", "migration"]


class CellGraphTraversal(StrictPayloadModel):
    nodes: tuple[CellGraphNode, ...]
    edges: tuple[CellGraphEdge, ...]
    truncated: bool


class CellEdgeWirePayload(StrictPayloadModel):
    """Sole strict v1 payload carried inside the Universal ContextUnit envelope."""

    format_version: Literal["contextunity.celledge/v1"] = CELL_EDGE_FORMAT_VERSION
    canonical_payload_bytes: str = Field(
        min_length=len(CELL_EDGE_BASE64_TAG) + 4,
        max_length=MAX_TAGGED_WIRE_LENGTH,
        pattern=r"^base64:[A-Za-z0-9+/]*={0,2}$",
    )
