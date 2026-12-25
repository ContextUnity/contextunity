"""SQLite regression proof for Engram identity and retry ownership."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    ProposeEngramInput,
    RejectEngramInput,
)
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    advance_source_cell,
    source_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _curator(store: SqliteBrainStore) -> EngramCurator:
    return EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )


def _command(
    cell_id: UUID, *, operation_id: UUID | None = None, markdown: str = "# identity"
) -> EngramCommand:
    return EngramCommand(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def _proposal(command: EngramCommand) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=command.operation_id,
        markdown=command.markdown,
        kind=command.kind,
        linked_cell_ids=command.linked_cell_ids,
        evidence_refs=command.evidence_refs,
        submitted_confidence=command.submitted_confidence,
    )


def _counts(store: SqliteBrainStore) -> tuple[int, int, int]:
    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT (SELECT COUNT(*) FROM engrams), "
            "(SELECT COUNT(*) FROM engram_replays), "
            "(SELECT COUNT(*) FROM engram_operations)"
        ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


@pytest.mark.asyncio
async def test_active_content_hash_is_subject_scoped_not_evidence_scoped(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "identity.sqlite3"))
    curator = _curator(store)
    first_source = await source_cell(store, user_id=None, visibility="tenant")
    second_source = await source_cell(store, user_id=None, visibility="tenant")
    first = _command(first_source.cell_id)
    created = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-a",
        command=first,
    )
    before = _counts(store)

    with pytest.raises(BrainValidationError, match="content hash"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project-a",
            command=first.model_copy(update={"operation_id": uuid4()}),
        )
    assert _counts(store) == before
    with pytest.raises(BrainValidationError, match="content hash"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project-a",
            command=_command(second_source.cell_id, markdown=first.markdown),
        )
    assert _counts(store) == before

    same_operation = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-a"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-a",
        command=first,
    )
    assert same_operation == created
    independent = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project-b"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project-b",
        command=_command(second_source.cell_id, markdown=first.markdown),
    )
    assert independent.engram_id != created.engram_id
    cross_user = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, "another-user", "project-a"),
        tenant_id=TENANT_ID,
        user_id="another-user",
        project_id="project-a",
        command=_command(first_source.cell_id, markdown=first.markdown),
    )
    assert cross_user.engram_id != created.engram_id


@pytest.mark.asyncio
async def test_archive_blocks_unchanged_canonical_evidence_but_allows_new_current_evidence(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "archive-identity.sqlite3"))
    curator = _curator(store)
    source = await source_cell(store)
    created = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(source.cell_id),
    )
    await curator.archive_engram(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=ArchiveEngramInput(
            operation_id=uuid4(), engram_id=created.engram_id, expected_revision=created.revision
        ),
    )
    before = _counts(store)
    with pytest.raises(BrainValidationError, match="archived canonical evidence"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=_command(source.cell_id, markdown="# distinct markdown"),
        )
    assert _counts(store) == before
    with pytest.raises(BrainValidationError, match="archived canonical evidence"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(_command(source.cell_id, markdown="# distinct markdown")),
        )
    assert _counts(store) == before

    advanced = await advance_source_cell(store, source)
    recreated = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(advanced.cell_id),
    )
    assert recreated.engram_id != created.engram_id


@pytest.mark.asyncio
@pytest.mark.parametrize("proposal_first", (False, True))
async def test_operation_id_cannot_cross_creation_and_proposal_kinds(
    tmp_path: Path, proposal_first: bool, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"operation-{proposal_first}.sqlite3"))
    curator = _curator(store)
    source = await source_cell(store)
    command = _command(source.cell_id)
    if proposal_first:
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(command),
        )
    else:
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=command,
        )
    before = _counts(store)

    with pytest.raises(BrainValidationError, match="different operation"):
        if proposal_first:
            await curator.curate_engram_candidate(
                subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=command,
            )
        else:
            await curator.propose_engram(
                subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                proposal=_proposal(command),
            )
    assert _counts(store) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal_kind", ("archive", "reject"))
@pytest.mark.parametrize("terminal_first", (False, True))
async def test_operation_id_cannot_cross_creation_and_terminal_kinds(
    tmp_path: Path,
    terminal_kind: str,
    terminal_first: bool,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"terminal-{terminal_kind}-{terminal_first}.sqlite3"))
    curator = _curator(store)
    source = await source_cell(store)
    creation = _command(source.cell_id)
    if terminal_kind == "archive":
        created = await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=creation
            if not terminal_first
            else creation.model_copy(update={"operation_id": uuid4()}),
        )
        terminal = ArchiveEngramInput(
            operation_id=creation.operation_id,
            engram_id=created.engram_id,
            expected_revision=created.revision,
        )
    else:
        created = await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(
                creation
                if not terminal_first
                else creation.model_copy(update={"operation_id": uuid4()})
            ),
        )
        terminal = RejectEngramInput(
            operation_id=creation.operation_id,
            engram_id=created.engram_id,
            expected_revision=created.revision,
        )

    if terminal_first:
        if terminal_kind == "archive":
            assert isinstance(terminal, ArchiveEngramInput)
            await curator.archive_engram(
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=terminal,
            )
        else:
            assert isinstance(terminal, RejectEngramInput)
            await curator.reject_engram(
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=terminal,
            )
    before = _counts(store)
    with pytest.raises(BrainValidationError, match="different operation"):
        if terminal_first and terminal_kind == "archive":
            await curator.curate_engram_candidate(
                subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=creation,
            )
        elif terminal_first:
            await curator.propose_engram(
                subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                proposal=_proposal(creation),
            )
        elif terminal_kind == "archive":
            assert isinstance(terminal, ArchiveEngramInput)
            await curator.archive_engram(
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=terminal,
            )
        else:
            assert isinstance(terminal, RejectEngramInput)
            await curator.reject_engram(
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=terminal,
            )
    assert _counts(store) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("supersession_first", (False, True))
async def test_operation_id_cannot_cross_curation_and_supersession(
    tmp_path: Path, supersession_first: bool, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / f"supersession-{supersession_first}.sqlite3"))
    curator = _curator(store)
    source = await source_cell(store)
    shared = _command(source.cell_id)
    original = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=shared
        if not supersession_first
        else shared.model_copy(update={"operation_id": uuid4()}),
    )
    supersession = _command(
        source.cell_id, operation_id=shared.operation_id, markdown="# corrected identity"
    ).model_copy(
        update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
    )
    if supersession_first:
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=supersession,
        )
    before = _counts(store)
    with pytest.raises(BrainValidationError, match="different operation"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=shared if supersession_first else supersession,
        )
    assert _counts(store) == before


@pytest.mark.asyncio
async def test_late_operation_ledger_failure_rolls_back_the_entire_creation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "ledger-rollback.sqlite3"))
    source = await source_cell(store)
    with store.get_sqlite_connection() as db:
        db.execute(
            """CREATE TRIGGER fail_operation_ledger BEFORE INSERT ON engram_operations
               BEGIN SELECT RAISE(ABORT, 'operation ledger failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="operation ledger failure"):
        await _curator(store).curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=_command(source.cell_id),
        )
    assert _counts(store) == (0, 0, 0)


@pytest.mark.asyncio
async def test_curator_rejects_mismatched_verified_subject_before_curation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "subject-mismatch.sqlite3"))
    curator = _curator(store)
    source = await source_cell(store)
    before = _counts(store)

    with pytest.raises(BrainValidationError, match="verified subject"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, "different-user", "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=_command(source.cell_id),
        )

    assert _counts(store) == before
