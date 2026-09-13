"""SQLite lifecycle proof for source-purge Engram cleanup."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import pytest
from contextunity.core.cell_source import CellSourceSubject, DeleteCellSourceCommand
from contextunity.core.engrams import ArchiveEngramInput
from services.brain.tests.engram_source_purge_support import apply_source, command, purge
from services.brain.tests.test_engram_source_purge import engram_counts

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_soft_delete_hides_an_engram_without_claiming_physical_erasure(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-soft-delete-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="soft-delete-source"
    )
    subject = engram_subject_factory(tenant_id, "operator", "project")
    created = await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_id),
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
    assert engram_counts(sqlite_store, tenant_id) == (1, 1, 1, 1, 1, 1, 0)


@pytest.mark.asyncio
async def test_purge_physically_deletes_engram_transition_history(
    sqlite_store: SqliteBrainStore,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    tenant_id = f"engram-source-purge-transition-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="transition-history"
    )
    created = await sqlite_store.curate_engram(
        subject=engram_subject_factory(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_id),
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
    await purge(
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
    source, revision_id, cell_id = await apply_source(
        sqlite_store, tenant_id=tenant_id, source_key="operation-identity-source"
    )
    original_command = command(cell_id=cell_id)
    subject = engram_subject_factory(tenant_id, "operator", "project")
    await sqlite_store.curate_engram(
        subject=subject,
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=original_command,
    )
    await purge(
        sqlite_store,
        tenant_id=tenant_id,
        source=source,
        revision_id=revision_id,
        max_dependency_rows=50_000,
    )
    with pytest.raises(
        BrainValidationError, match="accepted Engram replay is unavailable"
    ) as replay_error:
        await sqlite_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command,
        )
    assert original_command.markdown not in str(replay_error.value)
    with pytest.raises(
        BrainValidationError, match="operation_id was already accepted with a different request"
    ):
        await sqlite_store.curate_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            command=original_command.model_copy(update={"markdown": "# changed request\n"}),
        )
