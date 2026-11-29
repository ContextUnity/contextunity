"""Live PostgreSQL proof for redacted CellEdge supporting references."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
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
    UuidCellEdgeEvidenceRef,
    cell_edge_revision_content_hash,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import EngramCommand, EngramKind, EngramQuery, ProposeEngramInput
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder
from psycopg import AsyncConnection, sql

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
        agent_id="engram-edge-redaction-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-edge-redaction-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore, None]:
    async with migrated_postgres_store(brain_test_dsn, f"engram_edge_redaction_{uuid4().hex}") as store:
        yield store


async def _source_cell(store: PostgresBrainStore, *, tenant_id: str, key: str) -> UUID:
    result = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=key,
                source_uri=f"source://{key}",
                kind="knowledge",
            ),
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
        tenant_id=tenant_id, source_id=result.source_id, source_revision_id=result.revision_id
    )
    return snapshot.members[0].manifest_cell_id


async def _edge(
    store: PostgresBrainStore,
    *,
    tenant_id: str,
    source_cell_id: UUID,
    target_cell_id: UUID,
    evidence_refs: tuple[UuidCellEdgeEvidenceRef, ...],
    review: CellEdgeReviewInput,
) -> CellEdgeRevisionRef:
    content = CellEdgeRevisionContent(
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=evidence_refs,
        review=review,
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
                    evidence_refs=evidence_refs,
                    review=review,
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


def _command(cell_id: UUID, edge: CellEdgeRevisionRef) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="SECRET redacted supporting edge curate",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(edge,),
        submitted_confidence=0.5,
    )


def _proposal(cell_id: UUID, edge: CellEdgeRevisionRef) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="SECRET redacted supporting edge proposal",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(edge,),
        submitted_confidence=0.5,
    )


async def _seven_table_counts(store: PostgresBrainStore, *, tenant_id: str) -> tuple[int, ...]:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s) AS dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays,
                (SELECT COUNT(*)::integer FROM engram_transitions WHERE tenant_id = %(tenant_id)s) AS transitions
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    values = tuple(
        rows[0].get(key)
        for key in ("engrams", "revisions", "links", "evidence", "dependencies", "replays", "transitions")
    )
    assert all(isinstance(value, int) for value in values)
    return tuple(value for value in values if isinstance(value, int))


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_kind", ("evidence", "review"))
async def test_live_postgres_redacted_supporting_edge_reference_rejects_and_hides_engram(
    postgres_store: PostgresBrainStore, brain_test_dsn: str, reference_kind: str
) -> None:
    tenant_id = f"engram-edge-redaction-{uuid4().hex}"
    source = await _source_cell(postgres_store, tenant_id=tenant_id, key="source")
    target = await _source_cell(postgres_store, tenant_id=tenant_id, key="target")
    supporting = await _source_cell(postgres_store, tenant_id=tenant_id, key="supporting")
    supporting_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=supporting)
    edge = await _edge(
        postgres_store,
        tenant_id=tenant_id,
        source_cell_id=source,
        target_cell_id=target,
        evidence_refs=(supporting_ref,) if reference_kind == "evidence" else (),
        review=(
            CellEdgeReviewInput(review_state="reviewed", review_ref=supporting_ref)
            if reference_kind == "review"
            else CellEdgeReviewInput(review_state="not_required")
        ),
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(source, edge),
    )
    before = await _seven_table_counts(postgres_store, tenant_id=tenant_id)
    async with await AsyncConnection.connect(brain_test_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        await connection.execute(
            "UPDATE cell_sources SET redaction_status = 'redacted' "
            "WHERE tenant_id = %(tenant_id)s AND source_id = "
            "(SELECT source_id FROM cells WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s)",
            {"tenant_id": tenant_id, "cell_id": str(supporting)},
        )

    with pytest.raises(BrainValidationError) as curate_error:
        await postgres_store.curate_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=_command(source, edge).model_copy(update={"operation_id": uuid4()}),
        )
    assert "SECRET redacted supporting edge" not in str(curate_error.value)
    assert await _seven_table_counts(postgres_store, tenant_id=tenant_id) == before

    with pytest.raises(BrainValidationError) as proposal_error:
        await postgres_store.propose_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            proposal=_proposal(source, edge),
        )
    assert "SECRET redacted supporting edge" not in str(proposal_error.value)
    assert await _seven_table_counts(postgres_store, tenant_id=tenant_id) == before

    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
            scope=created.provenance.scope,
        )
        is None
    )
    assert (
        await postgres_store.query_engrams(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )
    assert await _seven_table_counts(postgres_store, tenant_id=tenant_id) == before
