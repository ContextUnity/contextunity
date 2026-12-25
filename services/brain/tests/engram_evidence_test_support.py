"""Transport-free Engram evidence builders owned by the Brain service suite."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from contextunity.core.cell_edges import (
    CellEdgeEvidenceRef,
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    cell_edge_revision_content_hash,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramDebugCaseEvidenceRef,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramKind,
)
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
)

from contextunity.brain.storage.contracts import BrainStorageProtocol

TENANT_ID = "tenant-a"


USER_ID = "user-a"


UnavailableEvidenceKind = Literal[
    "brain_synapse",
    "final_verdict",
    "execution_trace",
    "debug_case",
    "execution_trace_artifact",
]


UNAVAILABLE_EVIDENCE_KINDS: tuple[UnavailableEvidenceKind, ...] = (
    "brain_synapse",
    "final_verdict",
    "execution_trace",
    "debug_case",
    "execution_trace_artifact",
)


def unavailable_evidence(kind: UnavailableEvidenceKind) -> EngramEvidenceRef:
    """Build one valid, content-free reference whose owner does not exist."""
    if kind in ("brain_synapse", "final_verdict", "execution_trace"):
        return EngramEvidenceUuidRef(kind=kind, id=uuid4())
    if kind == "debug_case":
        return EngramDebugCaseEvidenceRef(kind=kind, id=uuid4(), occurrence_id=uuid4())
    return ExecutionTraceArtifactCellEdgeEvidenceRef(
        kind="execution_trace_artifact",
        artifact_ref=ExecutionTraceArtifactRef(
            artifact_id=uuid4(),
            identity=ExecutionTraceArtifactIdentity(
                tenant_id=TENANT_ID,
                project_id="platform",
                user_id=USER_ID,
                trace_id=uuid4(),
                graph_run_id=uuid4(),
                invocation_id=uuid4(),
                provider_attempt_id=uuid4(),
                artifact_kind="model_io",
            ),
            capture_state="redacted",
            storage_state="purged",
            request_bytes=0,
            response_bytes=0,
        ),
    )


@dataclass(frozen=True)
class SourceCellFixture:
    """Public metadata for one real canonical source member."""

    source: CellSourceRef
    source_id: UUID
    revision_id: UUID
    cell_id: UUID
    scope_path: str | None
    tenant_id: str
    user_id: str | None


@dataclass(frozen=True)
class EdgeFixture:
    """Public identity for one real current CellEdge revision."""

    edge_id: UUID
    revision_id: UUID
    content_hash: str
    source_cell_id: UUID
    target_cell_id: UUID

    tenant_id: str

    def evidence_ref(self) -> CellEdgeRevisionRef:
        """Return the exact evidence model used by Engram proposals."""
        return CellEdgeRevisionRef(
            edge_id=self.edge_id, revision_id=self.revision_id, content_hash=self.content_hash
        )


async def source_cell_id(store: BrainStorageProtocol) -> UUID:
    """Create a current user-private source and return its manifest-owned Cell."""
    return (await source_cell(store)).cell_id


async def source_cell(
    store: BrainStorageProtocol,
    *,
    tenant_id: str = TENANT_ID,
    user_id: str | None = USER_ID,
    source_key: str | None = None,
    scope_path: str | None = "tenant_a.engrams",
    visibility: Literal["user", "tenant"] = "user",
) -> SourceCellFixture:
    """Create one current source through the public lifecycle boundary."""
    key = source_key or f"engram-source-{uuid4().hex}"
    source_ref = CellSourceRef(
        source_key=key,
        source_uri=f"source://{key}",
        kind="knowledge",
    )
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
            expected_revision_id=None,
            source=source_ref,
            scope_path=scope_path,
            visibility=visibility,
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="source:1",
                    search_text="operator-approved source material",
                    title="engram-source.md",
                    payload={"filename": "engram-source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
    )
    return SourceCellFixture(
        source=source_ref,
        source_id=source.source_id,
        revision_id=source.revision_id,
        cell_id=snapshot.members[0].manifest_cell_id,
        scope_path=scope_path,
        tenant_id=tenant_id,
        user_id=user_id,
    )


async def advance_source_cell(
    store: BrainStorageProtocol, fixture: SourceCellFixture
) -> SourceCellFixture:
    """Advance a canonical source head through the public source command."""
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=fixture.tenant_id, user_id=fixture.user_id),
            expected_revision_id=fixture.revision_id,
            source=fixture.source,
            scope_path=fixture.scope_path,
            visibility="user" if fixture.user_id is not None else "tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="source:replacement",
                    search_text="replacement source material",
                    title="replacement.md",
                    payload={"filename": "replacement.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=fixture.tenant_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
    )
    return SourceCellFixture(
        source=fixture.source,
        source_id=source.source_id,
        revision_id=source.revision_id,
        cell_id=snapshot.members[0].manifest_cell_id,
        scope_path=fixture.scope_path,
        tenant_id=fixture.tenant_id,
        user_id=fixture.user_id,
    )


async def delete_source_cell(store: BrainStorageProtocol, fixture: SourceCellFixture) -> None:
    """Delete a canonical source through the public lifecycle boundary."""
    await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=fixture.tenant_id, user_id=fixture.user_id),
            source=fixture.source,
            scope_path=fixture.scope_path,
            expected_revision_id=fixture.revision_id,
        ),
        producer_source_type="manual",
    )


async def create_edge(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    source_cell_id: UUID,
    target_cell_id: UUID,
    review_ref: CellEdgeEvidenceRef | None = None,
) -> EdgeFixture:
    """Create one real CellEdge and return its exact immutable revision ref."""
    review = CellEdgeReviewInput(
        review_state="reviewed" if review_ref is not None else "not_required",
        review_ref=review_ref,
    )
    content = CellEdgeRevisionContent(
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=review,
        origin="api",
    )
    result = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        project_id="platform",
        request=CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_cell_id,
                    target_cell_id=target_cell_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=review,
                ),
            ),
        ),
    )
    edge = result.items[0].edge
    assert edge is not None
    return EdgeFixture(
        edge_id=edge.edge_id,
        revision_id=edge.revision_id,
        content_hash=cell_edge_revision_content_hash(content),
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        tenant_id=tenant_id,
    )


async def advance_edge(store: BrainStorageProtocol, fixture: EdgeFixture) -> EdgeFixture:
    """Advance a CellEdge head through the public revision boundary."""
    result = await store.revise_cell_edges(
        tenant_id=fixture.tenant_id,
        user_id=None,
        project_id="platform",
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id=fixture.tenant_id,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=fixture.edge_id,
                    expected_revision_id=fixture.revision_id,
                    weight=0.6,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = result.items[0].edge
    assert edge is not None
    content = CellEdgeRevisionContent(
        source_cell_id=fixture.source_cell_id,
        target_cell_id=fixture.target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.6,
        evidence_refs=(),
        review=CellEdgeReviewInput(review_state="not_required"),
        origin="api",
    )
    return EdgeFixture(
        edge_id=edge.edge_id,
        revision_id=edge.revision_id,
        content_hash=cell_edge_revision_content_hash(content),
        source_cell_id=fixture.source_cell_id,
        target_cell_id=fixture.target_cell_id,
        tenant_id=fixture.tenant_id,
    )


def engram_command(
    cell_id: UUID, *, operation_id: UUID | None = None, markdown: str = "# Curated runbook"
) -> EngramCommand:
    """Build one valid public Engram command against the current source Cell."""
    return EngramCommand(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


__all__ = (
    "TENANT_ID",
    "UNAVAILABLE_EVIDENCE_KINDS",
    "USER_ID",
    "EdgeFixture",
    "SourceCellFixture",
    "UnavailableEvidenceKind",
    "advance_edge",
    "advance_source_cell",
    "create_edge",
    "delete_source_cell",
    "engram_command",
    "source_cell",
    "source_cell_id",
    "unavailable_evidence",
)
