"""SQLite proof for the bounded public Engram reverse-resolution storage seam."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.search_cells import SearchScope
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command, source_managed_cell

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_reverse_resolution_is_batched_current_and_scope_bound(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    """One exact cell ref returns only the active current aggregate it actually reaches."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = UUID("00000000-0000-0000-0000-000000000383")
    source_id = UUID("00000000-0000-0000-0000-000000000384")
    source_revision_id = UUID("00000000-0000-0000-0000-000000000385")
    assert source_managed_cell(
        store,
        cell_id=cell_id,
        source_id=source_id,
        source_revision_id=source_revision_id,
        scope_path="tenant.docs",
    ) == str(cell_id)
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    created = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command(cell_id=str(cell_id)),
    )
    request = ResolveEngramsByEvidenceRefsRequest(
        evidence_refs=(BrainCellResolutionRef(id=cell_id),),
        scope=SearchScope(mode="exact", path="tenant.docs"),
        limit=1,
    )

    resolved = await store.resolve_engrams_by_evidence_refs(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=request,
    )

    assert len(resolved.matches) == 1
    assert resolved.matches[0].engram_id == created.engram_id
    assert resolved.matches[0].matched_ref == BrainCellResolutionRef(id=cell_id)
    assert resolved.matches[0].eligibility.eligible is True
    assert resolved.matches[0].visibility == "tenant"

    with store.get_sqlite_connection() as db:
        next_revision_id = str(uuid4())
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) SELECT ?, source_id, tenant_id, 2, ?, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, 0 FROM cell_source_revisions WHERE source_id = ?",
            (next_revision_id, str(uuid4()), str(source_id)),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE tenant_id = ? AND source_id = ?",
            (next_revision_id, "tenant-a", str(source_id)),
        )

    stale = await store.resolve_engrams_by_evidence_refs(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=request,
    )
    assert stale.matches == ()
