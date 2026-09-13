"""SQLite lookup proof for immutable CellEdge Engram evidence."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.test_engram_edge_evidence import (
    edge_command,
    edge_source_cell,
    insert_edge,
)

from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyTarget,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_edge_head_advance_never_retargets_existing_engram(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = edge_source_cell(store)
    target = edge_source_cell(store)
    edge = insert_edge(store, source_cell_id=source, target_cell_id=target)
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=edge_command(source, edge),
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
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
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
