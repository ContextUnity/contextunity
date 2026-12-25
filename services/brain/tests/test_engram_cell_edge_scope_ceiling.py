"""SQLite proof that CellEdge support Cells cannot bypass Curator target scope."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import CellEdgeRevisionRef, UuidCellEdgeEvidenceRef
from contextunity.core.engrams import EngramCommand, EngramKind
from contextunity.core.search_cells import SearchScope
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    create_edge,
    source_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.storage.sqlite import SqliteBrainStore

_ENGRAM_WRITE_TABLES = (
    "engrams",
    "engram_transitions",
    "engram_revisions",
    "engram_links",
    "engram_evidence",
    "engram_dependencies",
    "engram_edge_subject_receipts",
    "engram_replays",
    "engram_operations",
    "engram_view_indexes",
    "engram_view_generation_outcomes",
    "engram_view_sections",
)


def _curator(store: SqliteBrainStore) -> EngramCurator:
    return EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
    )


def _write_counts(store: SqliteBrainStore) -> tuple[int, ...]:
    with store.get_sqlite_connection() as db:
        return tuple(
            int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in _ENGRAM_WRITE_TABLES
        )


def _command(
    *,
    endpoint_ids: tuple[UUID, UUID],
    edge_ref: CellEdgeRevisionRef,
    target_scope: SearchScope,
) -> EngramCommand:
    """Create one direct public Curator request carrying only CellEdge evidence."""
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# CellEdge scope ceiling",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=endpoint_ids,
        evidence_refs=(edge_ref,),
        submitted_confidence=0.8,
        target_scope=target_scope,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint_scope", "support_scope", "target_scope"),
    (
        (
            "memory.private",
            "memory",
            SearchScope(mode="exact", path="memory.private"),
        ),
        (
            "memory.private.child",
            "memory",
            SearchScope(mode="descendants", path="memory.private", max_depth=1),
        ),
    ),
    ids=("exact", "descendants"),
)
async def test_curator_rejects_out_of_scope_cell_edge_support_before_all_writes(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
    endpoint_scope: str,
    support_scope: str,
    target_scope: SearchScope,
) -> None:
    """Current CellEdge support must not escape a direct Curator request's scope ceiling."""
    store = SqliteBrainStore(str(tmp_path / f"cell-edge-{endpoint_scope}.sqlite3"))
    source = await source_cell(store, scope_path=endpoint_scope, user_id=None, visibility="tenant")
    target = await source_cell(store, scope_path=endpoint_scope, user_id=None, visibility="tenant")
    support = await source_cell(store, scope_path=support_scope, user_id=None, visibility="tenant")
    edge = await create_edge(
        store,
        tenant_id=TENANT_ID,
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
        review_ref=UuidCellEdgeEvidenceRef(kind="brain_cell", id=support.cell_id),
    )

    with pytest.raises(BrainValidationError, match="target scope"):
        await _curator(store).curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project-a",
            command=_command(
                endpoint_ids=(source.cell_id, target.cell_id),
                edge_ref=edge.evidence_ref(),
                target_scope=target_scope,
            ),
        )

    assert _write_counts(store) == (0,) * len(_ENGRAM_WRITE_TABLES)


@pytest.mark.asyncio
async def test_curator_commits_cell_edge_when_all_current_support_is_in_exact_scope(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    """A complete current CellEdge closure within scope remains eligible for activation."""
    store = SqliteBrainStore(str(tmp_path / "cell-edge-exact-positive.sqlite3"))
    source = await source_cell(
        store, scope_path="memory.private", user_id=None, visibility="tenant"
    )
    target = await source_cell(
        store, scope_path="memory.private", user_id=None, visibility="tenant"
    )
    support = await source_cell(
        store, scope_path="memory.private", user_id=None, visibility="tenant"
    )
    edge = await create_edge(
        store,
        tenant_id=TENANT_ID,
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
        review_ref=UuidCellEdgeEvidenceRef(kind="brain_cell", id=support.cell_id),
    )

    record = await _curator(store).curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-a",
        command=_command(
            endpoint_ids=(source.cell_id, target.cell_id),
            edge_ref=edge.evidence_ref(),
            target_scope=SearchScope(mode="exact", path="memory.private"),
        ),
    )

    assert record.materialization_state == "active"
    assert record.governance_state == "provisional"
    assert record.eligibility.eligible is True
    assert _write_counts(store) == (1, 0, 1, 2, 1, 3, 1, 1, 1, 0, 0, 0)
