"""Live PostgreSQL parity for exact immutable CellEdge Engram evidence."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramCellEdgeSubjectReceipt,
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyTarget,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    cell_edge_revision_content_hash,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engram_resolution import ResolveEngramsByEvidenceRefsRequest
from contextunity.core.engram_view import EngramViewEvidenceCellEdge
from contextunity.core.engrams import EngramCommand, EngramKind, EngramQuery
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound, TokenBuilder

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-edge-evidence-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-edge-evidence-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore]:
    async with migrated_postgres_store(brain_test_dsn, f"engram_edge_evidence_{uuid4().hex}") as store:
        yield store


async def _source_cell(store: PostgresBrainStore, *, tenant_id: str, key: str) -> tuple[UUID, CellSourceRef, UUID]:
    source_ref = CellSourceRef(
        source_key=key,
        source_uri=f"source://{key}",
        kind="knowledge",
    )
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=source_ref,
            scope_path="project.engram",
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="record",
                    search_text=f"Current source evidence {key}",
                    title=f"{key}.txt",
                    payload={"filename": f"{key}.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id, source_id=source.source_id, source_revision_id=source.revision_id
    )
    return snapshot.members[0].manifest_cell_id, source_ref, source.revision_id


async def _advance_source(
    store: PostgresBrainStore,
    *,
    tenant_id: str,
    source: CellSourceRef,
    revision_id: UUID,
) -> None:
    _ = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=revision_id,
            source=source,
            scope_path="project.engram",
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="replacement",
                    search_text="Replacement endpoint source evidence",
                    title="replacement.txt",
                    payload={"filename": "replacement.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )


async def _edge(
    store: PostgresBrainStore, *, tenant_id: str, source_cell_id: UUID, target_cell_id: UUID
) -> CellEdgeRevisionRef:
    content = CellEdgeRevisionContent(
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=CellEdgeReviewInput(review_state="not_required"),
        origin="api",
    )
    created = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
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
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = created.items[0].edge
    assert edge is not None
    return CellEdgeRevisionRef(
        edge_id=edge.edge_id,
        revision_id=edge.revision_id,
        content_hash=cell_edge_revision_content_hash(content),
    )


async def _engram_counts(store: PostgresBrainStore, *, tenant_id: str) -> tuple[int, int, int, int, int]:
    """Read tenant-scoped Engram rows through the store's RLS tenant context."""
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    row = rows[0]
    engrams = row.get("engrams")
    revisions = row.get("revisions")
    links = row.get("links")
    evidence = row.get("evidence")
    replays = row.get("replays")
    assert isinstance(engrams, int)
    assert isinstance(revisions, int)
    assert isinstance(links, int)
    assert isinstance(evidence, int)
    assert isinstance(replays, int)
    return engrams, revisions, links, evidence, replays


def _command(cell_id: UUID, edge: CellEdgeRevisionRef) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# Live exact CellEdge evidence",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(edge,),
        submitted_confidence=0.5,
    )


@pytest.mark.asyncio
async def test_live_postgres_rechecks_exact_edge_hash_head_and_endpoints(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-edge-evidence-{uuid4().hex}"
    source, _, _ = await _source_cell(postgres_store, tenant_id=tenant_id, key="source")
    target, _, _ = await _source_cell(postgres_store, tenant_id=tenant_id, key="target")
    edge = await _edge(postgres_store, tenant_id=tenant_id, source_cell_id=source, target_cell_id=target)
    command = _command(source, edge)
    subject = _subject(tenant_id, "operator", "project")
    created = await postgres_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command,
    )
    lookup = EngramDependencyLookup(
        project_id="project",
        kind=EngramDependencyKind.CELL_EDGE_REVISION,
        dependency_id=edge.edge_id,
        edge_revision_id=edge.revision_id,
        content_hash=edge.content_hash,
        source_cell_id=source,
        target_cell_id=target,
    )
    assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=lookup) == (
        EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),
    )
    request = ResolveEngramsByEvidenceRefsRequest(evidence_refs=(edge,), scope=SearchScope(mode="tenant"), limit=1)
    resolved = await postgres_store.resolve_engrams_by_evidence_refs(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        request=request,
    )
    assert len(resolved.matches) == 1
    match = resolved.matches[0]
    assert (match.engram_id, match.revision, match.matched_ref) == (
        created.engram_id,
        created.revision,
        edge,
    )
    for mismatch in (
        edge.model_copy(update={"revision_id": uuid4()}),
        edge.model_copy(update={"content_hash": "0" * 64}),
    ):
        assert (
            await postgres_store.resolve_engrams_by_evidence_refs(
                subject=subject,
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project",
                request=request.model_copy(update={"evidence_refs": (mismatch,)}),
            )
        ).matches == ()
    foreign_tenant_id = f"{tenant_id}-foreign"
    foreign = await postgres_store.resolve_engrams_by_evidence_refs(
        subject=_subject(foreign_tenant_id, "operator", "project"),
        tenant_id=foreign_tenant_id,
        user_id="operator",
        project_id="project",
        request=request,
    )
    assert foreign.matches == ()
    for mismatch in (
        replace(lookup, edge_revision_id=uuid4()),
        replace(lookup, content_hash="0" * 64),
        replace(lookup, source_cell_id=target),
        replace(lookup, target_cell_id=source),
    ):
        assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=mismatch) == ()
    with pytest.raises(BrainValidationError, match="CellEdge evidence"):
        await postgres_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=_command(source, edge.model_copy(update={"content_hash": "0" * 64})),
        )

    revised = await postgres_store.revise_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=edge.edge_id,
                    expected_revision_id=edge.revision_id,
                    weight=0.6,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    assert revised.decision == "applied"
    assert (
        await postgres_store.resolve_engrams_by_evidence_refs(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            request=request,
        )
    ).matches == ()
    assert (
        await postgres_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.query_engrams(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_live_postgres_source_head_advance_rejects_direct_and_replay(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-edge-source-head-{uuid4().hex}"
    source, _, _ = await _source_cell(postgres_store, tenant_id=tenant_id, key="source")
    target, target_ref, target_revision = await _source_cell(postgres_store, tenant_id=tenant_id, key="target")
    edge = await _edge(postgres_store, tenant_id=tenant_id, source_cell_id=source, target_cell_id=target)
    command = _command(source, edge)
    subject = _subject(tenant_id, "operator", "project")
    created = await postgres_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command,
    )

    await _advance_source(
        postgres_store,
        tenant_id=tenant_id,
        source=target_ref,
        revision_id=target_revision,
    )
    before_direct_rejection = await _engram_counts(postgres_store, tenant_id=tenant_id)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command.model_copy(update={"operation_id": uuid4()}),
        )
    assert await _engram_counts(postgres_store, tenant_id=tenant_id) == before_direct_rejection
    before_replay_rejection = await _engram_counts(postgres_store, tenant_id=tenant_id)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await postgres_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command,
        )
    assert await _engram_counts(postgres_store, tenant_id=tenant_id) == before_replay_rejection
    assert (
        await postgres_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.query_engrams(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_live_postgres_persists_and_revalidates_celledge_subject_receipts(
    postgres_store: PostgresBrainStore,
) -> None:
    """A durable receipt is exact, tenant-scoped, and rejects a corrupted replay."""
    tenant_id = f"engram-edge-receipt-{uuid4().hex}"
    source, _, _ = await _source_cell(postgres_store, tenant_id=tenant_id, key="source")
    target, _, _ = await _source_cell(postgres_store, tenant_id=tenant_id, key="target")
    edge = await _edge(postgres_store, tenant_id=tenant_id, source_cell_id=source, target_cell_id=target)
    command = _command(source, edge)
    subject = _subject(tenant_id, "operator", "project")
    created = await postgres_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command,
    )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            "SELECT receipt_json FROM engram_edge_subject_receipts "
            "WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s AND revision = 1",
            {"tenant_id": tenant_id, "engram_id": str(created.engram_id)},
        )
    assert len(rows) == 1
    receipt = EngramCellEdgeSubjectReceipt.model_validate(rows[0]["receipt_json"])
    assert (receipt.edge_id, receipt.edge_revision_id, receipt.edge_content_hash) == (
        edge.edge_id,
        edge.revision_id,
        edge.content_hash,
    )
    assert receipt.owner_user_id == "operator"
    assert receipt.project.project_id == "project"
    assert await postgres_store.materialize_engram_view_edge_rows(
        subject=subject, tenant_id=tenant_id, record=created
    ) == (
        EngramViewEvidenceCellEdge(
            edge_id=edge.edge_id,
            revision_id=edge.revision_id,
            content_hash=edge.content_hash,
            relation=CellRelation.SUPPORTS,
        ),
    )
    assert (
        await postgres_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command,
        )
        == created
    )

    async with await postgres_store.tenant_connection(tenant_id) as connection:
        _ = await connection.execute(
            "UPDATE engram_edge_subject_receipts SET receipt_json = '{}'::jsonb "
            "WHERE tenant_id = %s AND engram_id = %s AND revision = 1",
            (tenant_id, str(created.engram_id)),
        )
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await postgres_store.materialize_engram_view_edge_rows(subject=subject, tenant_id=tenant_id, record=created)
    before = await _engram_counts(postgres_store, tenant_id=tenant_id)
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await postgres_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=command,
        )
    assert await _engram_counts(postgres_store, tenant_id=tenant_id) == before
