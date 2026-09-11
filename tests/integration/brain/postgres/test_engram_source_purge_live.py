"""Live PostgreSQL proof for physical Engram source-purge parity."""

from __future__ import annotations

import asyncio
import json
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    StaleSourceRevisionError,
)
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import (
    CellSourceSubject,
    DeleteCellSourceCommand,
)
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramRecord,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_source_purge_support import advance_source as _advance_source
from services.brain.tests.engram_source_purge_support import apply_source as _apply_source
from services.brain.tests.engram_source_purge_support import command as _command
from services.brain.tests.engram_source_purge_support import purge as _purge
from tests.integration.brain.engram_test_support import create_edge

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
        agent_id="engram-purge-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-purge-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


async def _engram_counts(store: PostgresBrainStore, tenant_id: str) -> tuple[int, int, int, int, int, int, int]:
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
    row = rows[0]
    engrams = row.get("engrams")
    revisions = row.get("revisions")
    links = row.get("links")
    evidence = row.get("evidence")
    dependencies = row.get("dependencies")
    replays = row.get("replays")
    transitions = row.get("transitions")
    assert isinstance(engrams, int)
    assert isinstance(revisions, int)
    assert isinstance(links, int)
    assert isinstance(evidence, int)
    assert isinstance(dependencies, int)
    assert isinstance(replays, int)
    assert isinstance(transitions, int)
    return engrams, revisions, links, evidence, dependencies, replays, transitions


@pytest.mark.asyncio
async def test_purge_physically_removes_linked_evidence_and_superseded_engrams(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="purge-bound-source"
    )
    original = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    replacement = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id, previous=original.engram_id, revision=original.revision),
    )
    _, _, supporting_cell_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="evidence-only-support",
        scope_path="purge.engrams.purge_bound_source",
    )
    evidence_only = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "evidence-operator", "project"),
        tenant_id=tenant_id,
        user_id="evidence-operator",
        project_id="project",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Evidence-only Engram\n",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(supporting_cell_id,),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
            submitted_confidence=0.8,
        ),
    )
    other_tenant = f"engram-source-purge-other-{uuid4().hex}"
    _, _, other_cell_id = await _apply_source(postgres_store, tenant_id=other_tenant, source_key="unaffected-source")
    unaffected = await postgres_store.curate_engram(
        subject=_subject(other_tenant, "operator", "project"),
        tenant_id=other_tenant,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=other_cell_id),
    )
    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )
    assert await _engram_counts(postgres_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(replacement.engram_id),
        )
        is None
    )
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "evidence-operator", "project"),
            tenant_id=tenant_id,
            user_id="evidence-operator",
            project_id="project",
            engram_id=str(evidence_only.engram_id),
        )
        is None
    )
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(supporting_cell_id)) is not None
    assert await _engram_counts(postgres_store, other_tenant) == (1, 1, 1, 1, 1, 1, 0)
    assert (
        await postgres_store.get_engram(
            subject=_subject(other_tenant, "operator", "project"),
            tenant_id=other_tenant,
            user_id="operator",
            project_id="project",
            engram_id=str(unaffected.engram_id),
        )
        == unaffected
    )


@pytest.mark.asyncio
async def test_postgres_purge_rejects_multihop_and_fanin_predecessor_closure_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-predecessor-{uuid4().hex}"
    _, _, cell_a = await _apply_source(postgres_store, tenant_id=tenant_id, source_key="predecessor-source")
    source_b, revision_b, cell_b = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="successor-source",
        scope_path="purge.engrams.predecessor_source",
    )
    predecessor = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_a, markdown="# Purge predecessor\n"),
    )
    middle = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(
            cell_id=cell_a,
            previous=predecessor.engram_id,
            revision=predecessor.revision,
            markdown="# Purge middle\n",
        ),
    )
    successor = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(
            cell_id=cell_b,
            previous=middle.engram_id,
            revision=middle.revision,
            markdown="# Purge successor\n",
        ),
    )
    fan_in_predecessors: list[tuple[EngramRecord, UUID]] = []
    for index in range(3):
        _, _, fan_in_cell_id = await _apply_source(
            postgres_store,
            tenant_id=tenant_id,
            source_key=f"fan-in-predecessor-{index}",
            scope_path="purge.engrams.predecessor_source",
        )
        fan_in_predecessors.append(
            (
                await postgres_store.curate_engram(
                    subject=_subject(tenant_id, "operator", "project"),
                    tenant_id=tenant_id,
                    user_id="operator",
                    project_id="project",
                    command=_command(cell_id=fan_in_cell_id, markdown=f"# Purge fan-in {index}\n"),
                ),
                fan_in_cell_id,
            )
        )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        for index, (fan_in_predecessor, _) in enumerate(fan_in_predecessors):
            await connection.execute(
                """INSERT INTO engram_transitions (
                    engram_id, revision, tenant_id, operation_id, request_digest, transition,
                    expected_revision, previous_lifecycle, previous_eligibility, lifecycle, eligibility,
                    successor_engram_id
                ) VALUES (
                    %(engram_id)s::uuid, 2, %(tenant_id)s, %(operation_id)s::uuid, %(request_digest)s,
                    'supersede', 1, 'active', 'provisional', 'superseded', 'provisional', %(successor_engram_id)s::uuid
                )""",
                {
                    "engram_id": str(fan_in_predecessor.engram_id),
                    "tenant_id": tenant_id,
                    "operation_id": str(uuid4()),
                    "request_digest": f"fan-in-transition-{index}",
                    "successor_engram_id": str(successor.engram_id),
                },
            )
        await connection.commit()
    before = await _engram_counts(postgres_store, tenant_id)
    exact_two_pass_bound = 3 + 2 * (sum(before) + before[3])
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            postgres_store,
            tenant_id=tenant_id,
            source=source_b,
            revision_id=revision_b,
            max_dependency_rows=exact_two_pass_bound,
            scope_path="purge.engrams.predecessor_source",
        )
    assert await _engram_counts(postgres_store, tenant_id) == before
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(cell_b)) is not None
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            postgres_store,
            tenant_id=tenant_id,
            source=source_b,
            revision_id=revision_b,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.predecessor_source",
        )
    assert await _engram_counts(postgres_store, tenant_id) == before
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(cell_a)) is not None
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(cell_b)) is not None
    assert successor.engram_id != predecessor.engram_id


@pytest.mark.asyncio
async def test_postgres_purge_erases_engram_referencing_an_edge_with_a_purged_endpoint(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-edge-{uuid4().hex}"
    _, _, source_cell_id = await _apply_source(postgres_store, tenant_id=tenant_id, source_key="edge-surviving-source")
    endpoint_source, endpoint_revision_id, endpoint_cell_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="edge-purged-source",
        scope_path="purge.engrams.edge_surviving_source",
    )
    edge = await create_edge(
        postgres_store,
        tenant_id=tenant_id,
        source_cell_id=source_cell_id,
        target_cell_id=endpoint_cell_id,
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Edge endpoint purge Engram\n",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(source_cell_id,),
            evidence_refs=(edge.evidence_ref(),),
            submitted_confidence=0.8,
        ),
    )
    endpoint_revision_id = await _advance_source(
        postgres_store,
        tenant_id=tenant_id,
        source=endpoint_source,
        revision_id=endpoint_revision_id,
        scope_path="purge.engrams.edge_surviving_source",
    )
    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=endpoint_source,
        revision_id=endpoint_revision_id,
        max_dependency_rows=50_000,
        scope_path="purge.engrams.edge_surviving_source",
    )
    assert await _engram_counts(postgres_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None


@pytest.mark.asyncio
async def test_postgres_purge_erases_review_ref_edge_and_transitive_engram(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-review-ref-{uuid4().hex}"
    _, _, source_cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="review-surviving-source"
    )
    _, _, edge_target_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="review-edge-target",
        scope_path="purge.engrams.review_surviving_source",
    )
    purged_source, purged_revision_id, purged_cell_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="review-owner-source",
        scope_path="purge.engrams.review_surviving_source",
    )
    edge = await create_edge(
        postgres_store,
        tenant_id=tenant_id,
        source_cell_id=source_cell_id,
        target_cell_id=edge_target_id,
        review_ref=EngramEvidenceUuidRef(kind="brain_cell", id=purged_cell_id),
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Review reference purge Engram\n",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(source_cell_id,),
            evidence_refs=(edge.evidence_ref(),),
            submitted_confidence=0.8,
        ),
    )
    latest_revision_id = await _advance_source(
        postgres_store,
        tenant_id=tenant_id,
        source=purged_source,
        revision_id=purged_revision_id,
        scope_path="purge.engrams.review_surviving_source",
    )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        edge_rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edges WHERE edge_id = %(edge_id)s::uuid) AS edges,
                (SELECT COUNT(*)::integer FROM cell_edge_revisions WHERE edge_id = %(edge_id)s::uuid) AS revisions
            """,
            {"edge_id": str(edge.edge_id)},
        )
    assert edge_rows == [{"edges": 1, "revisions": 1}]

    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=purged_source,
        revision_id=latest_revision_id,
        max_dependency_rows=50_000,
        scope_path="purge.engrams.review_surviving_source",
    )

    async with await postgres_store.tenant_connection(tenant_id) as connection:
        edge_rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_edges WHERE edge_id = %(edge_id)s::uuid) AS edges,
                (SELECT COUNT(*)::integer FROM cell_edge_revisions WHERE edge_id = %(edge_id)s::uuid) AS revisions
            """,
            {"edge_id": str(edge.edge_id)},
        )
    assert edge_rows == [{"edges": 0, "revisions": 0}]
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(edge_target_id)) is not None
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(purged_cell_id)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reference_shape",
    ("unknown", "missing_kind", "invalid_cell_uuid", "duplicate_evidence", "duplicate_provenance", "duplicate_index"),
)
async def test_postgres_purge_rejects_malformed_or_duplicate_canonical_rows_without_mutation(
    postgres_store: PostgresBrainStore,
    reference_shape: str,
) -> None:
    tenant_id = f"engram-source-purge-unknown-{uuid4().hex}"
    source, revision_id, source_cell_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="unknown-purged-source",
        scope_path="purge.engrams.unknown_surviving_source",
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=source_cell_id),
    )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        if reference_shape == "duplicate_evidence":
            await connection.execute(
                """INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json)
                   SELECT engram_id, revision, tenant_id, ordinal + 1, reference_json
                   FROM engram_evidence WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid""",
                {"tenant_id": tenant_id, "engram_id": str(created.engram_id)},
            )
        elif reference_shape == "duplicate_provenance":
            await connection.execute(
                """UPDATE engram_revisions SET provenance = provenance || provenance
                   WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid""",
                {"tenant_id": tenant_id, "engram_id": str(created.engram_id)},
            )
        elif reference_shape == "duplicate_index":
            await connection.execute(
                """INSERT INTO engram_dependencies (
                    engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash
                ) SELECT engram_id, revision, tenant_id, project_id, dependency_kind, %(dependency_id)s::uuid,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash
                  FROM engram_dependencies
                 WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid""",
                {
                    "dependency_id": str(uuid4()),
                    "tenant_id": tenant_id,
                    "engram_id": str(created.engram_id),
                },
            )
        else:
            reference_json = {
                "unknown": {"kind": "unknown_evidence", "id": str(source_cell_id)},
                "missing_kind": {"id": str(source_cell_id)},
                "invalid_cell_uuid": {"kind": "brain_cell", "id": "not-a-uuid"},
            }[reference_shape]
            await connection.execute(
                """UPDATE engram_evidence SET reference_json = %(reference_json)s::jsonb
                   WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid""",
                {
                    "reference_json": json.dumps(reference_json),
                    "tenant_id": tenant_id,
                    "engram_id": str(created.engram_id),
                },
            )
        await connection.commit()
    expected_rows = {
        "duplicate_evidence": (2, 1, 1),
        "duplicate_provenance": (1, 1, 2),
        "duplicate_index": (1, 2, 1),
    }.get(reference_shape, (1, 1, 1))
    async with await postgres_store.tenant_connection(tenant_id) as observer:
        rows = await fetch_all(
            observer,
            """SELECT (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid) AS evidence_count,
                      (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid) AS index_count,
                      (SELECT jsonb_array_length(provenance) FROM engram_revisions WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s::uuid) AS provenance_count""",
            {"tenant_id": tenant_id, "engram_id": str(created.engram_id)},
        )
    assert rows == [
        {"evidence_count": expected_rows[0], "index_count": expected_rows[1], "provenance_count": expected_rows[2]}
    ]
    before = await _engram_counts(postgres_store, tenant_id)
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.unknown_surviving_source",
        )
    assert await _engram_counts(postgres_store, tenant_id) == before
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None


@pytest.mark.asyncio
async def test_purge_rejects_engram_dependencies_over_bound_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    bound = 4  # One canonical one-member source: Cell + manifest + revision + embedding job.
    control_tenant = f"engram-source-purge-bound-control-{uuid4().hex}"
    control_source, control_revision_id, _ = await _apply_source(
        postgres_store, tenant_id=control_tenant, source_key="bounded-source"
    )
    await _purge(
        postgres_store,
        tenant_id=control_tenant,
        source=control_source,
        revision_id=control_revision_id,
        max_dependency_rows=bound,
    )
    tenant_id = f"engram-source-purge-bound-target-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(postgres_store, tenant_id=tenant_id, source_key="bounded-source")
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    before = await _engram_counts(postgres_store, tenant_id)
    with pytest.raises(BrainValidationError, match="dependency bound"):
        await _purge(
            postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=bound,
        )
    assert await _engram_counts(postgres_store, tenant_id) == before
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        == created
    )


@pytest.mark.asyncio
async def test_purge_latest_revision_erases_evidence_only_engram_from_historical_source_member(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-history-{uuid4().hex}"
    source, revision_id, old_cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="historical-source"
    )
    _, _, supporting_cell_id = await _apply_source(
        postgres_store,
        tenant_id=tenant_id,
        source_key="historical-support",
        scope_path="purge.engrams.historical_source",
    )
    evidence_only = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Historical evidence Engram\n",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(supporting_cell_id,),
            evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=old_cell_id),),
            submitted_confidence=0.8,
        ),
    )
    latest_revision_id = await _advance_source(
        postgres_store, tenant_id=tenant_id, source=source, revision_id=revision_id
    )
    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=latest_revision_id,
        max_dependency_rows=50_000,
    )
    assert await _engram_counts(postgres_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(evidence_only.engram_id),
        )
        is None
    )
    assert await postgres_store.get_cell(tenant_id=tenant_id, cell_id=str(supporting_cell_id)) is not None


@pytest.mark.asyncio
async def test_soft_delete_hides_an_engram_without_claiming_physical_erasure(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-soft-delete-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="soft-delete-source"
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    deleted = await postgres_store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            source=source,
            scope_path="purge.engrams.soft_delete_source",
            expected_revision_id=revision_id,
        ),
        producer_source_type="manual",
    )
    assert deleted.outcome == "deleted"
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await _engram_counts(postgres_store, tenant_id) == (1, 1, 1, 1, 1, 1, 0)


@pytest.mark.asyncio
async def test_postgres_purge_physically_deletes_engram_transition_history(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-transition-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="transition-history"
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    curator = EngramCurator(
        storage=postgres_store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    await curator.archive_engram(
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=ArchiveEngramInput(
            operation_id=uuid4(), engram_id=created.engram_id, expected_revision=created.revision
        ),
    )
    async with await postgres_store.tenant_connection(tenant_id, "operator") as connection:
        rows = await fetch_all(connection, "SELECT COUNT(*)::integer AS count FROM engram_transitions", {})
    assert rows == [{"count": 1}]

    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )

    async with await postgres_store.tenant_connection(tenant_id, "operator") as connection:
        rows = await fetch_all(connection, "SELECT COUNT(*)::integer AS count FROM engram_transitions", {})
    assert rows == [{"count": 0}]


@pytest.mark.asyncio
async def test_postgres_purge_preserves_engram_operation_identity(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-operation-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        postgres_store, tenant_id=tenant_id, source_key="operation-identity-source"
    )
    original_command = _command(cell_id=cell_id)
    await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=original_command,
    )
    await _purge(
        postgres_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )
    with pytest.raises(BrainValidationError) as replay_error:
        await postgres_store.curate_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command,
        )
    assert str(replay_error.value) == "accepted Engram replay is unavailable"
    assert original_command.markdown not in str(replay_error.value)

    with pytest.raises(BrainValidationError) as digest_error:
        await postgres_store.curate_engram(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command.model_copy(update={"markdown": "# changed request\n"}),
        )
    assert str(digest_error.value) == "operation_id was already accepted with a different request"


@pytest.mark.asyncio
async def test_postgres_active_source_purge_survives_store_restart(
    postgres_store: PostgresBrainStore,
    brain_test_dsn: str,
) -> None:
    tenant_id = f"engram-source-purge-restart-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(postgres_store, tenant_id=tenant_id, source_key="restart-source")
    await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    await postgres_store.close()
    restarted = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        await _purge(
            restarted,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
        )
        assert await _engram_counts(restarted, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    finally:
        await restarted.close()


@pytest.mark.asyncio
async def test_postgres_source_head_race_has_one_committed_revision(
    concurrent_postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-head-race-{uuid4().hex}"
    source, revision_id, _ = await _apply_source(
        concurrent_postgres_store, tenant_id=tenant_id, source_key="head-race-source"
    )
    outcomes = await asyncio.gather(
        _advance_source(
            concurrent_postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
        ),
        _advance_source(
            concurrent_postgres_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
        ),
        return_exceptions=True,
    )
    winner_revision_ids = [outcome for outcome in outcomes if isinstance(outcome, UUID)]
    assert len(winner_revision_ids) == 1
    assert sum(isinstance(outcome, StaleSourceRevisionError) for outcome in outcomes) == 1
    async with await concurrent_postgres_store.tenant_connection(tenant_id) as connection:
        head_rows = await fetch_all(
            connection,
            """
            SELECT current_revision_id, revision_number,
                   (SELECT COUNT(*)::integer FROM cell_source_revisions AS revisions
                    WHERE revisions.tenant_id = cell_sources.tenant_id
                      AND revisions.source_id = cell_sources.source_id) AS revision_count
            FROM cell_sources
            WHERE tenant_id = %(tenant_id)s AND source_key = %(source_key)s
            """,
            {"tenant_id": tenant_id, "source_key": source.source_key},
        )
    assert len(head_rows) == 1
    assert str(head_rows[0]["current_revision_id"]) == str(winner_revision_ids[0])
    assert head_rows[0]["revision_number"] == 2
    assert head_rows[0]["revision_count"] == 2
