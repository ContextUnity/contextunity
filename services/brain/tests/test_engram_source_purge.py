"""SQLite proof that source purge physically erases dependent Engrams."""

from __future__ import annotations

import json
from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import CellSourceSubject, DeleteCellSourceCommand
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramRecord,
)
from services.brain.tests.engram_source_purge_support import advance_source as _advance_source
from services.brain.tests.engram_source_purge_support import apply_source as _apply_source
from services.brain.tests.engram_source_purge_support import command as _command
from services.brain.tests.engram_source_purge_support import purge as _purge
from services.brain.tests.engram_source_purge_support import (
    sqlite_purge_reconciliation_snapshot as _purge_reconciliation_snapshot,
)
from tests.integration.brain.engram_test_support import create_edge

from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _engram_counts(
    store: SqliteBrainStore, tenant_id: str
) -> tuple[int, int, int, int, int, int, int]:
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM engrams WHERE tenant_id = ?) AS engrams,
                (SELECT COUNT(*) FROM engram_revisions WHERE tenant_id = ?) AS revisions,
                (SELECT COUNT(*) FROM engram_links WHERE tenant_id = ?) AS links,
                (SELECT COUNT(*) FROM engram_evidence WHERE tenant_id = ?) AS evidence,
                (SELECT COUNT(*) FROM engram_dependencies WHERE tenant_id = ?) AS dependencies,
                (SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ?) AS replays
                ,(SELECT COUNT(*) FROM engram_transitions WHERE tenant_id = ?) AS transitions
            """,
            (tenant_id, tenant_id, tenant_id, tenant_id, tenant_id, tenant_id, tenant_id),
        ).fetchone()
    assert row is not None
    values = tuple(int(row[index]) for index in range(7))
    return values[0], values[1], values[2], values[3], values[4], values[5], values[6]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("source_id", lambda: str(uuid4())),
        ("source_revision_id", lambda: str(uuid4())),
        ("source_content_hash", lambda: "sha256:" + "0" * 64),
        ("source_manifest_hash", lambda: "sha256:" + "1" * 64),
        ("project_id", lambda: "wrong-project"),
    ),
)
async def test_purge_rejects_corrupt_canonical_dependency_index_without_mutation(
    sqlite_store: SqliteBrainStore,
    field: str,
    value: Callable[[], str],
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-reconcile-{field}-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key=f"reconcile-{field}"
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    with sqlite_store.get_sqlite_connection() as connection:
        if field == "project_id":
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute(
                "UPDATE engram_dependencies SET project_id = ? WHERE tenant_id = ? AND engram_id = ?",
                (value(), tenant_id, str(created.engram_id)),
            )
        else:
            column = {
                "source_id": "source_id",
                "source_revision_id": "source_revision_id",
                "source_content_hash": "source_content_hash",
                "source_manifest_hash": "source_manifest_hash",
            }[field]
            connection.execute(
                "UPDATE engram_dependencies SET source_id = CASE WHEN ? = 'source_id' THEN ? ELSE source_id END, "
                "source_revision_id = CASE WHEN ? = 'source_revision_id' THEN ? ELSE source_revision_id END, "
                "source_content_hash = CASE WHEN ? = 'source_content_hash' THEN ? ELSE source_content_hash END, "
                "source_manifest_hash = CASE WHEN ? = 'source_manifest_hash' THEN ? ELSE source_manifest_hash END "
                "WHERE tenant_id = ? AND engram_id = ? AND dependency_kind = 'brain_cell'",
                (
                    column,
                    value(),
                    column,
                    value(),
                    column,
                    value(),
                    column,
                    value(),
                    tenant_id,
                    str(created.engram_id),
                ),
            )
    snapshot = _purge_reconciliation_snapshot(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
        )
    assert (
        _purge_reconciliation_snapshot(sqlite_store, tenant_id=tenant_id, revision_id=revision_id)
        == snapshot
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    (
        "missing",
        "duplicate_index",
        "duplicate_evidence",
        "duplicate_provenance",
        "evidence_mismatch",
    ),
)
async def test_purge_reconciles_missing_extra_and_mismatched_canonical_receipts(
    sqlite_store: SqliteBrainStore,
    mutation: str,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-reconcile-{mutation}-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key=f"reconcile-{mutation}"
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    with sqlite_store.get_sqlite_connection() as connection:
        if mutation == "missing":
            connection.execute(
                "DELETE FROM engram_dependencies WHERE tenant_id = ? AND engram_id = ?",
                (tenant_id, str(created.engram_id)),
            )
        elif mutation == "duplicate_index":
            connection.execute(
                """INSERT INTO engram_dependencies (
                    engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash
                ) SELECT engram_id, revision, tenant_id, project_id, dependency_kind, ?,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash
                  FROM engram_dependencies WHERE tenant_id = ? AND engram_id = ?""",
                (str(uuid4()), tenant_id, str(created.engram_id)),
            )
        elif mutation == "duplicate_evidence":
            connection.execute(
                """INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json)
                   SELECT engram_id, revision, tenant_id, ordinal + 1, reference_json
                   FROM engram_evidence WHERE tenant_id = ? AND engram_id = ?""",
                (tenant_id, str(created.engram_id)),
            )
        elif mutation == "duplicate_provenance":
            connection.execute(
                """UPDATE engram_revisions
                   SET provenance = json_insert(provenance, '$[1]', json_extract(provenance, '$[0]'))
                   WHERE tenant_id = ? AND engram_id = ?""",
                (tenant_id, str(created.engram_id)),
            )
        else:
            _, _, unrelated_cell_id = await _apply_source(
                sqlite_store,
                tenant_id=tenant_id,
                source_key="reconcile-evidence-unrelated",
                scope_path=f"purge.engrams.reconcile_{mutation}",
            )
            connection.execute(
                "UPDATE engram_evidence SET reference_json = ? WHERE tenant_id = ? AND engram_id = ?",
                (
                    json.dumps({"kind": "brain_cell", "id": str(unrelated_cell_id)}),
                    tenant_id,
                    str(created.engram_id),
                ),
            )
    snapshot = _purge_reconciliation_snapshot(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_id
    )
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
        )

    assert (
        _purge_reconciliation_snapshot(sqlite_store, tenant_id=tenant_id, revision_id=revision_id)
        == snapshot
    )


@pytest.mark.asyncio
async def test_purge_physically_removes_linked_evidence_and_superseded_engrams(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="purge-bound-source"
    )
    operator_subject = engram_subject_factory(tenant_id, "operator", "project")
    evidence_subject = engram_subject_factory(tenant_id, "evidence-operator", "project")
    original = await sqlite_store.curate_engram(
        subject=operator_subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    replacement = await sqlite_store.curate_engram(
        subject=operator_subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id, previous=original.engram_id, revision=original.revision),
    )
    _, _, supporting_cell_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="evidence-only-support",
        scope_path="purge.engrams.purge_bound_source",
    )
    evidence_only = await sqlite_store.curate_engram(
        subject=evidence_subject,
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
    _, _, other_cell_id = await _apply_source(
        sqlite_store, tenant_id=other_tenant, source_key="unaffected-source"
    )
    unaffected = await sqlite_store.curate_engram(
        subject=engram_subject_factory(other_tenant, "operator", "project"),
        tenant_id=other_tenant,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=other_cell_id),
    )
    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )
    assert _engram_counts(sqlite_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await sqlite_store.get_engram(
            subject=operator_subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(replacement.engram_id),
        )
        is None
    )
    assert (
        await sqlite_store.get_engram(
            subject=evidence_subject,
            tenant_id=tenant_id,
            user_id="evidence-operator",
            project_id="project",
            engram_id=str(evidence_only.engram_id),
        )
        is None
    )
    assert (
        await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(supporting_cell_id))
        is not None
    )
    assert _engram_counts(sqlite_store, other_tenant) == (1, 1, 1, 1, 1, 1, 0)
    assert (
        await sqlite_store.get_engram(
            subject=engram_subject_factory(other_tenant, "operator", "project"),
            tenant_id=other_tenant,
            user_id="operator",
            project_id="project",
            engram_id=str(unaffected.engram_id),
        )
        == unaffected
    )


@pytest.mark.asyncio
async def test_purge_rejects_multihop_and_fanin_predecessor_closure_without_mutation(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-predecessor-{uuid4().hex}"
    _source_a, _, cell_a = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="predecessor-source"
    )
    source_b, revision_b, cell_b = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="successor-source",
        scope_path="purge.engrams.predecessor_source",
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    predecessor = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_a),
    )
    middle = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(
            cell_id=cell_a, previous=predecessor.engram_id, revision=predecessor.revision
        ),
    )
    successor = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_b, previous=middle.engram_id, revision=middle.revision),
    )
    fan_in_predecessors: list[tuple[EngramRecord, UUID]] = []
    for index in range(3):
        _, _, fan_in_cell_id = await _apply_source(
            sqlite_store,
            tenant_id=tenant_id,
            source_key=f"fan-in-predecessor-{index}",
            scope_path="purge.engrams.predecessor_source",
        )
        fan_in_predecessors.append(
            (
                await sqlite_store.curate_engram(
                    subject=subject,
                    tenant_id=tenant_id,
                    user_id="operator",
                    project_id="project",
                    command=_command(cell_id=fan_in_cell_id, markdown=f"# fan-in {index}\n"),
                ),
                fan_in_cell_id,
            )
        )
    with sqlite_store.get_sqlite_connection() as connection:
        for index, (fan_in_predecessor, _) in enumerate(fan_in_predecessors):
            connection.execute(
                """INSERT INTO engram_transitions (
                    engram_id, revision, tenant_id, operation_id, request_digest, transition,
                    expected_revision, previous_lifecycle, previous_eligibility, lifecycle, eligibility,
                    successor_engram_id
                ) VALUES (?, 2, ?, ?, ?, 'supersede', 1, 'active', 'provisional', 'superseded', 'provisional', ?)""",
                (
                    str(fan_in_predecessor.engram_id),
                    tenant_id,
                    str(uuid4()),
                    f"fan-in-transition-{index}",
                    str(successor.engram_id),
                ),
            )
    before = _purge_reconciliation_snapshot(
        sqlite_store, tenant_id=tenant_id, revision_id=revision_b
    )
    with pytest.raises(BrainValidationError, match="dependency bound"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source_b,
            revision_id=revision_b,
            max_dependency_rows=5,
            scope_path="purge.engrams.predecessor_source",
        )
    assert (
        _purge_reconciliation_snapshot(sqlite_store, tenant_id=tenant_id, revision_id=revision_b)
        == before
    )
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source_b,
            revision_id=revision_b,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.predecessor_source",
        )

    assert (
        _purge_reconciliation_snapshot(sqlite_store, tenant_id=tenant_id, revision_id=revision_b)
        == before
    )
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(cell_a)) is not None
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(cell_b)) is not None
    assert successor.engram_id != predecessor.engram_id


@pytest.mark.asyncio
async def test_purge_erases_engram_referencing_an_edge_with_a_purged_endpoint(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-edge-{uuid4().hex}"
    _, _, source_cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="edge-surviving-source"
    )
    endpoint_source, endpoint_revision_id, endpoint_cell_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="edge-purged-source",
        scope_path="purge.engrams.edge_surviving_source",
    )
    edge = await create_edge(
        sqlite_store,
        tenant_id=tenant_id,
        source_cell_id=source_cell_id,
        target_cell_id=endpoint_cell_id,
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    created = await sqlite_store.curate_engram(
        subject=subject,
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
        sqlite_store,
        tenant_id=tenant_id,
        source=endpoint_source,
        revision_id=endpoint_revision_id,
        scope_path="purge.engrams.edge_surviving_source",
    )
    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=endpoint_source,
        revision_id=endpoint_revision_id,
        max_dependency_rows=50_000,
        scope_path="purge.engrams.edge_surviving_source",
    )
    assert _engram_counts(sqlite_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await sqlite_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None


@pytest.mark.asyncio
async def test_purge_erases_review_ref_edge_and_transitive_engram(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-review-ref-{uuid4().hex}"
    _, _, source_cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="review-surviving-source"
    )
    _, _, edge_target_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="review-edge-target",
        scope_path="purge.engrams.review_surviving_source",
    )
    purged_source, purged_revision_id, purged_cell_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="review-owner-source",
        scope_path="purge.engrams.review_surviving_source",
    )
    edge = await create_edge(
        sqlite_store,
        tenant_id=tenant_id,
        source_cell_id=source_cell_id,
        target_cell_id=edge_target_id,
        review_ref=EngramEvidenceUuidRef(kind="brain_cell", id=purged_cell_id),
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    created = await sqlite_store.curate_engram(
        subject=subject,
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
        sqlite_store,
        tenant_id=tenant_id,
        source=purged_source,
        revision_id=purged_revision_id,
        scope_path="purge.engrams.review_surviving_source",
    )
    with sqlite_store.get_sqlite_connection() as connection:
        edge_rows = connection.execute(
            "SELECT (SELECT COUNT(*) FROM cell_edges WHERE edge_id = ?), "
            "(SELECT COUNT(*) FROM cell_edge_revisions WHERE edge_id = ?)",
            (str(edge.edge_id), str(edge.edge_id)),
        ).fetchone()
    assert edge_rows is not None and tuple(edge_rows) == (1, 1)
    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=purged_source,
        revision_id=latest_revision_id,
        max_dependency_rows=50_000,
        scope_path="purge.engrams.review_surviving_source",
    )
    with sqlite_store.get_sqlite_connection() as connection:
        edge_rows = connection.execute(
            "SELECT (SELECT COUNT(*) FROM cell_edges WHERE edge_id = ?), "
            "(SELECT COUNT(*) FROM cell_edge_revisions WHERE edge_id = ?)",
            (str(edge.edge_id), str(edge.edge_id)),
        ).fetchone()
    assert edge_rows is not None and tuple(edge_rows) == (0, 0)
    assert (
        await sqlite_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(edge_target_id)) is not None
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(purged_cell_id)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_shape", ("unknown", "missing_kind", "invalid_cell_uuid"))
async def test_purge_rejects_malformed_engram_evidence_without_mutation(
    sqlite_store: SqliteBrainStore,
    reference_shape: str,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-unknown-{uuid4().hex}"
    _, _, surviving_cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="unknown-surviving-source"
    )
    source, revision_id, source_cell_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="unknown-purged-source",
        scope_path="purge.engrams.unknown_surviving_source",
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=surviving_cell_id),
    )
    reference_json = {
        "unknown": {"kind": "unknown_evidence", "id": str(source_cell_id)},
        "missing_kind": {"id": str(source_cell_id)},
        "invalid_cell_uuid": {"kind": "brain_cell", "id": "not-a-uuid"},
    }[reference_shape]
    with sqlite_store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE engram_evidence SET reference_json = ? WHERE tenant_id = ? AND engram_id = ?",
            (
                json.dumps(reference_json),
                tenant_id,
                str(created.engram_id),
            ),
        )
    before = _engram_counts(sqlite_store, tenant_id)
    with pytest.raises(SourceLifecycleStateError, match="Engram purge dependency reconciliation"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=50_000,
            scope_path="purge.engrams.unknown_surviving_source",
        )
    assert _engram_counts(sqlite_store, tenant_id) == before
    assert await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(source_cell_id)) is not None


@pytest.mark.asyncio
async def test_purge_rejects_engram_dependencies_over_bound_without_mutation(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    bound = 4  # One canonical one-member source: Cell + manifest + revision + embedding job.
    control_tenant = f"engram-source-purge-bound-control-{uuid4().hex}"
    control_source, control_revision_id, _ = await _apply_source(
        sqlite_store, tenant_id=control_tenant, source_key="bounded-source"
    )
    await _purge(
        sqlite_store,
        tenant_id=control_tenant,
        source=control_source,
        revision_id=control_revision_id,
        max_dependency_rows=bound,
    )

    tenant_id = f"engram-source-purge-bound-target-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="bounded-source"
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    created = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    before = _engram_counts(sqlite_store, tenant_id)

    with pytest.raises(BrainValidationError, match="dependency bound"):
        await _purge(
            sqlite_store,
            tenant_id=tenant_id,
            source=source,
            revision_id=revision_id,
            max_dependency_rows=bound,
        )

    assert _engram_counts(sqlite_store, tenant_id) == before
    assert (
        await sqlite_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        == created
    )


@pytest.mark.asyncio
async def test_purge_latest_revision_erases_evidence_only_engram_from_historical_source_member(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-history-{uuid4().hex}"
    source, revision_id, old_cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="historical-source"
    )
    _, _, supporting_cell_id = await _apply_source(
        sqlite_store,
        tenant_id=tenant_id,
        source_key="historical-support",
        scope_path="purge.engrams.historical_source",
    )
    evidence_only = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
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
        sqlite_store, tenant_id=tenant_id, source=source, revision_id=revision_id
    )

    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=latest_revision_id,
        max_dependency_rows=50_000,
    )

    assert _engram_counts(sqlite_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    assert (
        await sqlite_store.get_engram(
            subject=engram_subject_factory(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(evidence_only.engram_id),
        )
        is None
    )
    assert (
        await sqlite_store.get_cell(tenant_id=tenant_id, cell_id=str(supporting_cell_id))
        is not None
    )


@pytest.mark.asyncio
async def test_soft_delete_hides_an_engram_without_claiming_physical_erasure(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-soft-delete-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="soft-delete-source"
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    created = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )

    deleted = await sqlite_store.delete_cell_source(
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
        await sqlite_store.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert _engram_counts(sqlite_store, tenant_id) == (1, 1, 1, 1, 1, 1, 0)


@pytest.mark.asyncio
async def test_purge_physically_deletes_engram_transition_history(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-transition-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="transition-history"
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=_command(cell_id=cell_id),
    )
    curator = EngramCurator(
        storage=sqlite_store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    await curator.archive_engram(
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=ArchiveEngramInput(
            operation_id=uuid4(), engram_id=created.engram_id, expected_revision=created.revision
        ),
    )
    with sqlite_store.get_sqlite_connection() as connection:
        row = connection.execute("SELECT COUNT(*) FROM engram_transitions").fetchone()
    assert row is not None and row[0] == 1

    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )

    with sqlite_store.get_sqlite_connection() as connection:
        row = connection.execute("SELECT COUNT(*) FROM engram_transitions").fetchone()
    assert row is not None and row[0] == 0


@pytest.mark.asyncio
async def test_purge_preserves_engram_operation_identity(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-operation-{uuid4().hex}"
    source, revision_id, cell_id = await _apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="operation-identity-source"
    )
    original_command = _command(cell_id=cell_id)
    subject = engram_subject_factory(tenant_id, "operator", "project")
    await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=original_command,
    )
    await _purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )
    with pytest.raises(BrainValidationError) as replay_error:
        await sqlite_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command,
        )
    assert str(replay_error.value) == "accepted Engram replay is unavailable"
    assert original_command.markdown not in str(replay_error.value)

    with pytest.raises(BrainValidationError) as digest_error:
        await sqlite_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command.model_copy(update={"markdown": "# changed request\n"}),
        )
    assert str(digest_error.value) == "operation_id was already accepted with a different request"
