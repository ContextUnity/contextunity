"""SQLite proof for exact immutable CellEdge evidence in Engram curation."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellRelation,
    UuidCellEdgeEvidenceRef,
    cell_edge_revision_content_hash,
)
from contextunity.core.engrams import EngramCommand, EngramKind, EngramQuery, ProposeEngramInput
from contextunity.core.parsing import json_dumps

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyRow,
    EngramDependencyTarget,
)
from contextunity.brain.engrams.edge_evidence import sqlite_dependencies
from contextunity.brain.engrams.provenance import provenance_from_dependencies
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _source_cell(
    store: SqliteBrainStore,
    *,
    tenant_id: str = "tenant-a",
    redaction_status: Literal["not_redacted", "redacted"] = "not_redacted",
) -> UUID:
    source_id = uuid4()
    revision_id = uuid4()
    cell_id = uuid4()
    content = f"current source cell {cell_id}"
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_sources (source_id, tenant_id, identity_hash, source_family, ingestion_kind, source_key, visibility, redaction_status, owner_source_type, state, revision_number) VALUES (?, ?, ?, 'ingestion', 'knowledge', ?, 'tenant', ?, 'manual', 'active', 1)",
            (
                str(source_id),
                tenant_id,
                sha256(str(source_id).encode()).hexdigest(),
                str(source_id),
                redaction_status,
            ),
        )
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) VALUES (?, ?, ?, 1, ?, ?, 'ingest', 'fixture', 'v1', 'manual', ?, ?, 'created', 'active', 1)",
            (
                str(revision_id),
                str(source_id),
                tenant_id,
                str(uuid4()),
                content_hash,
                redaction_status,
                content_hash,
            ),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE tenant_id = ? AND source_id = ?",
            (str(revision_id), tenant_id, str(source_id)),
        )
        db.execute(
            "INSERT INTO cells (id, tenant_id, cell_kind, source_type, source_id, source_revision_id, source_record_key, content, content_hash, visibility) VALUES (?, ?, 'document', 'manual', ?, ?, 'fixture:0', ?, ?, 'tenant')",
            (str(cell_id), tenant_id, str(source_id), str(revision_id), content, content_hash),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id, ordinal, record_key, cell_id, content_hash) VALUES (?, ?, ?, 0, 'fixture:0', ?, ?)",
            (tenant_id, str(source_id), str(revision_id), str(cell_id), content_hash),
        )
    return cell_id


def _edge(
    store: SqliteBrainStore,
    *,
    source_cell_id: UUID,
    target_cell_id: UUID,
    tenant_id: str = "tenant-a",
    evidence_refs: tuple[UuidCellEdgeEvidenceRef, ...] = (),
    review: CellEdgeReviewInput | None = None,
) -> CellEdgeRevisionRef:
    edge_id = uuid4()
    revision_id = uuid4()
    content = CellEdgeRevisionContent(
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=evidence_refs,
        review=review or CellEdgeReviewInput(review_state="not_required"),
        origin="api",
    )
    content_hash = cell_edge_revision_content_hash(content)
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_edge_revisions (tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash) VALUES (?, ?, ?, 1, ?, ?, 'SUPPORTS', 0.5, ?, ?, 'api', ?)",
            (
                tenant_id,
                str(edge_id),
                str(revision_id),
                str(source_cell_id),
                str(target_cell_id),
                json_dumps(
                    [reference.model_dump(mode="json") for reference in content.evidence_refs]
                ),
                content.review.model_dump_json(),
                content_hash,
            ),
        )
        db.execute(
            "INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id, relation, current_revision_id) VALUES (?, ?, ?, ?, 'SUPPORTS', ?)",
            (tenant_id, str(edge_id), str(source_cell_id), str(target_cell_id), str(revision_id)),
        )
    return CellEdgeRevisionRef(edge_id=edge_id, revision_id=revision_id, content_hash=content_hash)


def _command(cell_id: UUID, edge: CellEdgeRevisionRef) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# Exact edge evidence",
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


def _seven_table_counts(store: SqliteBrainStore, *, tenant_id: str) -> tuple[int, ...]:
    tables = (
        "engrams",
        "engram_revisions",
        "engram_links",
        "engram_evidence",
        "engram_dependencies",
        "engram_replays",
        "engram_transitions",
    )
    with store.get_sqlite_connection() as db:
        return tuple(
            int(
                db.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ?", (tenant_id,)
                ).fetchone()[0]
            )
            for table in tables
        )


def test_dependency_identity_models_reject_impossible_field_combinations() -> None:
    with pytest.raises(ValueError, match="BrainCell"):
        EngramDependencyLookup(
            project_id="project-a",
            kind=EngramDependencyKind.BRAIN_CELL,
            dependency_id=uuid4(),
            source_revision_id=uuid4(),
            source_content_hash="sha256:" + "a" * 64,
            source_manifest_hash="sha256:" + "b" * 64,
            edge_revision_id=uuid4(),
        )
    with pytest.raises(ValueError, match="CellEdge"):
        EngramDependencyRow(
            kind=EngramDependencyKind.CELL_EDGE_REVISION,
            dependency_id=str(uuid4()),
            edge_revision_id=str(uuid4()),
            content_hash="a" * 64,
            source_cell_id=str(uuid4()),
        )


def test_provenance_hash_commits_to_closed_edge_identity_and_ref_order(tmp_path: Path) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    left = _edge(store, source_cell_id=source, target_cell_id=target)
    right = left.model_copy(update={"revision_id": uuid4(), "content_hash": "f" * 64})
    with store.get_sqlite_connection() as db:
        left_only = sqlite_dependencies(
            db,
            tenant_id="tenant-a",
            user_id="user-a",
            linked_cell_ids=(source,),
            evidence_refs=(left,),
        )
    right_only = provenance_from_dependencies(left_only.provenance.dependencies, (right,))
    ordered = provenance_from_dependencies(left_only.provenance.dependencies, (left, right))
    reversed_order = provenance_from_dependencies(left_only.provenance.dependencies, (right, left))

    assert left_only.provenance.dependency_hash == right_only.dependency_hash
    assert left_only.provenance.source_hash != right_only.source_hash
    assert ordered.source_hash == reversed_order.source_hash


@pytest.mark.asyncio
async def test_curate_accepts_only_current_exact_tenant_edge_without_mutation(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    edge = _edge(store, source_cell_id=source, target_cell_id=target)

    created = await store.curate_engram(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(source, edge),
    )
    invalid_refs = (
        edge.model_copy(update={"content_hash": "0" * 64}),
        edge.model_copy(update={"revision_id": uuid4()}),
        _edge(
            store,
            source_cell_id=_source_cell(store, tenant_id="tenant-b"),
            target_cell_id=_source_cell(store, tenant_id="tenant-b"),
            tenant_id="tenant-b",
        ),
    )
    for invalid_ref in invalid_refs:
        with pytest.raises(BrainValidationError, match="CellEdge evidence"):
            await store.curate_engram(
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                command=_command(source, invalid_ref),
            )

    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM engram_dependencies").fetchone()[0] == 3
    assert created.evidence_refs == (edge,)
    with store.get_sqlite_connection() as db:
        row = db.execute(
            """SELECT project_id, dependency_id, edge_revision_id, content_hash,
                      source_cell_id, target_cell_id
               FROM engram_dependencies
               WHERE engram_id = ? AND dependency_kind = 'cell_edge_revision'""",
            (str(created.engram_id),),
        ).fetchone()
    assert row is not None
    assert dict(row) == {
        "project_id": "project-a",
        "dependency_id": str(edge.edge_id),
        "edge_revision_id": str(edge.revision_id),
        "content_hash": edge.content_hash,
        "source_cell_id": str(source),
        "target_cell_id": str(target),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_kind", ("evidence", "review"))
async def test_redacted_supporting_edge_reference_rejects_curate_propose_and_read(
    tmp_path: Path, reference_kind: Literal["evidence", "review"]
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"redacted-edge-{reference_kind}.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    supporting = _source_cell(store)
    supporting_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=supporting)
    edge = _edge(
        store,
        source_cell_id=source,
        target_cell_id=target,
        evidence_refs=(supporting_ref,) if reference_kind == "evidence" else (),
        review=(
            CellEdgeReviewInput(review_state="reviewed", review_ref=supporting_ref)
            if reference_kind == "review"
            else None
        ),
    )
    created = await store.curate_engram(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(source, edge),
    )
    before = _seven_table_counts(store, tenant_id="tenant-a")
    with store.get_sqlite_connection() as db:
        for cell_id in (source, target):
            status = db.execute(
                "SELECT redaction_status FROM cell_sources "
                "WHERE tenant_id = ? AND source_id = (SELECT source_id FROM cells WHERE id = ?)",
                ("tenant-a", str(cell_id)),
            ).fetchone()[0]
            assert status == "not_redacted"
        db.execute(
            "UPDATE cell_sources SET redaction_status = 'redacted' "
            "WHERE tenant_id = ? AND source_id = (SELECT source_id FROM cells WHERE id = ?)",
            ("tenant-a", str(supporting)),
        )

    with pytest.raises(BrainValidationError) as curate_error:
        await store.curate_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(source, edge).model_copy(
                update={
                    "operation_id": uuid4(),
                    "markdown": "SECRET redacted supporting edge curate",
                }
            ),
        )
    assert "SECRET redacted supporting edge" not in str(curate_error.value)
    assert _seven_table_counts(store, tenant_id="tenant-a") == before

    with pytest.raises(BrainValidationError) as proposal_error:
        await store.propose_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            proposal=_proposal(source, edge),
        )
    assert "SECRET redacted supporting edge" not in str(proposal_error.value)
    assert _seven_table_counts(store, tenant_id="tenant-a") == before

    assert (
        await store.get_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await store.query_engrams(
            tenant_id="tenant-a", user_id="user-a", project_id="project-a", query=EngramQuery()
        )
        == ()
    )
    assert _seven_table_counts(store, tenant_id="tenant-a") == before


@pytest.mark.asyncio
async def test_head_advance_or_endpoint_lifecycle_change_makes_edge_engram_unreadable(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    edge = _edge(store, source_cell_id=source, target_cell_id=target)
    created = await store.curate_engram(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(source, edge),
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cell_sources SET state = 'deleted' WHERE tenant_id = ? AND source_id = (SELECT source_id FROM cells WHERE id = ?)",
            ("tenant-a", str(target)),
        )

    assert (
        await store.get_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await store.query_engrams(
            tenant_id="tenant-a", user_id="user-a", project_id="project-a", query=EngramQuery()
        )
        == ()
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("reference_kind", ("evidence", "review"))
async def test_deleted_or_revised_supporting_edge_reference_makes_engram_unreadable(
    tmp_path: Path, reference_kind: str
) -> None:
    """Currentness closes over immutable edge evidence and review references."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    supporting = _source_cell(store)
    ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=supporting)
    edge = _edge(
        store,
        source_cell_id=source,
        target_cell_id=target,
        evidence_refs=(ref,) if reference_kind == "evidence" else (),
        review=CellEdgeReviewInput(review_state="reviewed", review_ref=ref)
        if reference_kind == "review"
        else None,
    )
    created = await store.curate_engram(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(source, edge),
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cell_sources SET state = 'deleted' WHERE source_id = "
            "(SELECT source_id FROM cells WHERE id = ?)",
            (str(supporting),),
        )

    assert (
        await store.get_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await store.query_engrams(
            tenant_id="tenant-a", user_id="user-a", project_id="project-a", query=EngramQuery()
        )
        == ()
    )


@pytest.mark.asyncio
async def test_stale_edge_endpoint_source_head_rejects_curation_without_mutation(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    edge = _edge(store, source_cell_id=source, target_cell_id=target)
    with store.get_sqlite_connection() as db:
        source_id = db.execute(
            "SELECT source_id FROM cells WHERE id = ?", (str(target),)
        ).fetchone()[0]
        revision_id = uuid4()
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) SELECT ?, source_id, tenant_id, 2, ?, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, 0 FROM cell_source_revisions WHERE source_id = ?",
            (str(revision_id), str(uuid4()), source_id),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE source_id = ?",
            (str(revision_id), source_id),
        )

    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await store.curate_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(source, edge),
        )
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_edge_head_advance_never_retargets_existing_engram(tmp_path: Path) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = _source_cell(store)
    target = _source_cell(store)
    edge = _edge(store, source_cell_id=source, target_cell_id=target)
    created = await store.curate_engram(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(source, edge),
    )
    successor_id = uuid4()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_edge_revisions (tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash) SELECT tenant_id, edge_id, ?, 2, source_cell_id, target_cell_id, relation, 0.6, evidence_refs, review, origin, ? FROM cell_edge_revisions WHERE tenant_id = ? AND edge_id = ? AND revision_id = ?",
            (str(successor_id), "f" * 64, "tenant-a", str(edge.edge_id), str(edge.revision_id)),
        )
        db.execute(
            "UPDATE cell_edges SET current_revision_id = ? WHERE tenant_id = ? AND edge_id = ?",
            (str(successor_id), "tenant-a", str(edge.edge_id)),
        )

    assert (
        await store.get_engram(
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert await store.find_engram_dependents(
        tenant_id="tenant-a",
        lookup=EngramDependencyLookup(
            project_id="project-a",
            kind=EngramDependencyKind.CELL_EDGE_REVISION,
            dependency_id=edge.edge_id,
            edge_revision_id=edge.revision_id,
            content_hash=edge.content_hash,
            source_cell_id=source,
            target_cell_id=target,
        ),
    ) == (EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),)
    exact_lookup = EngramDependencyLookup(
        project_id="project-a",
        kind=EngramDependencyKind.CELL_EDGE_REVISION,
        dependency_id=edge.edge_id,
        edge_revision_id=edge.revision_id,
        content_hash=edge.content_hash,
        source_cell_id=source,
        target_cell_id=target,
    )
    for mismatch in (
        replace(exact_lookup, edge_revision_id=uuid4()),
        replace(exact_lookup, content_hash="0" * 64),
        replace(exact_lookup, source_cell_id=target),
        replace(exact_lookup, target_cell_id=source),
    ):
        assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=mismatch) == ()
    assert (
        await store.find_engram_dependents(
            tenant_id="tenant-a",
            lookup=EngramDependencyLookup(
                project_id="project-a",
                kind=EngramDependencyKind.CELL_EDGE_REVISION,
                dependency_id=edge.edge_id,
                edge_revision_id=successor_id,
                content_hash="f" * 64,
                source_cell_id=source,
                target_cell_id=target,
            ),
        )
        == ()
    )
