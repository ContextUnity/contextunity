"""SQLite proof that Curator re-resolves closed Engram owner evidence."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import EngramCommand, EngramKind
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import (
    seed_full_union_owner_evidence,
    source_managed_cell,
)

from contextunity.brain.engrams.dependency_reconciliation import (
    parse_canonical_dependencies,
    validate_canonical_dependency_closure,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_curator_revalidates_full_owner_union_and_reconciliation_is_closed(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    """Owner receipts pin every non-Cell owner and fail closed after a source change."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = UUID(source_managed_cell(store, scope_path="project.memory"))
    with store.get_sqlite_connection() as db:
        evidence = seed_full_union_owner_evidence(db)
    command = EngramCommand(
        operation_id=uuid4(),
        markdown="# Full evidence union",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=evidence.evidence_refs,
        submitted_confidence=0.8,
    )
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    created = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )

    assert created.provenance.scope.path == "project.memory"
    assert created.provenance.visibility == "private"
    assert {receipt.evidence_ref.kind for receipt in created.provenance.owner_receipts} == {
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "execution_trace_artifact",
    }
    canonical = parse_canonical_dependencies(
        provenance_value=[created.provenance.model_dump(mode="json")],
        links=[str(cell_id)],
        evidence_values=[reference.model_dump(mode="json") for reference in created.evidence_refs],
    )
    assert canonical.provenance == created.provenance
    validate_canonical_dependency_closure(canonical, edge_endpoints={})
    with store.get_sqlite_connection() as db:
        dependency_count = db.execute(
            "SELECT COUNT(*) FROM engram_dependencies WHERE engram_id = ?",
            (str(created.engram_id),),
        ).fetchone()[0]
        db.execute("UPDATE execution_traces SET payload_digest = ?", ("b" * 64,))
    assert dependency_count == 1
    assert (
        await store.get_engram(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
