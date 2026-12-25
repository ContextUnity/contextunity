"""SQLite rollback proof for late Engram reverse-index writes."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramEvidenceUuidRef,
    EngramKind,
    ProposeEngramInput,
    RejectEngramInput,
)
from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    engram_command,
    source_cell_id,
)

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _engram_counts(store: SqliteBrainStore) -> tuple[int, int, int, int, int, int, int]:
    with store.get_sqlite_connection() as db:
        row = db.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM engrams),
                (SELECT COUNT(*) FROM engram_revisions),
                (SELECT COUNT(*) FROM engram_links),
                (SELECT COUNT(*) FROM engram_evidence),
                (SELECT COUNT(*) FROM engram_dependencies),
                (SELECT COUNT(*) FROM engram_replays),
                (SELECT COUNT(*) FROM engram_transitions)
            """
        ).fetchone()
    assert row is not None
    (
        engrams,
        revisions,
        links,
        evidence,
        dependencies,
        replays,
        transitions,
    ) = row
    return (
        int(engrams),
        int(revisions),
        int(links),
        int(evidence),
        int(dependencies),
        int(replays),
        int(transitions),
    )


@contextmanager
def _late_child_failure(store: SqliteBrainStore, *, table: str) -> Generator[None, None, None]:
    trigger = f"test_fail_{table}"
    with store.get_sqlite_connection() as db:
        db.execute(
            f"""
            CREATE TRIGGER {trigger}
            BEFORE INSERT ON {table}
            BEGIN
                SELECT RAISE(ABORT, 'late Engram child failure');
            END
            """
        )
    try:
        yield
    finally:
        with store.get_sqlite_connection() as db:
            db.execute(f"DROP TRIGGER IF EXISTS {trigger}")


def _proposal(cell_id: UUID) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# rollback draft",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


@pytest.mark.asyncio
async def test_sqlite_curation_replay_failure_rolls_back_reverse_index_rows(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(str(tmp_path / "rollback.sqlite3"))
    cell_id = await source_cell_id(store)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "project")

    with _late_child_failure(store, table="engram_replays"):
        with pytest.raises(sqlite3.IntegrityError, match="late Engram child failure"):
            await store.curate_engram(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=engram_command(cell_id),
            )

    assert _engram_counts(store) == (0, 0, 0, 0, 0, 0, 0)


@pytest.mark.asyncio
async def test_sqlite_proposal_replay_failure_rolls_back_reverse_index_rows(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(str(tmp_path / "rollback.sqlite3"))
    cell_id = await source_cell_id(store)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "project")

    with _late_child_failure(store, table="engram_replays"):
        with pytest.raises(sqlite3.IntegrityError, match="late Engram child failure"):
            await store.propose_engram(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                proposal=_proposal(cell_id),
            )

    assert _engram_counts(store) == (0, 0, 0, 0, 0, 0, 0)


@pytest.mark.asyncio
async def test_sqlite_supersession_transition_failure_rolls_back_predecessor_and_children(
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    store = SqliteBrainStore(str(tmp_path / "rollback.sqlite3"))
    cell_id = await source_cell_id(store)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "project")
    original = await store.curate_engram(
        subject=subject,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=engram_command(cell_id),
    )
    before = _engram_counts(store)

    with _late_child_failure(store, table="engram_transitions"):
        with pytest.raises(sqlite3.IntegrityError, match="late Engram child failure"):
            await store.curate_engram(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=engram_command(
                    cell_id,
                    operation_id=uuid4(),
                    markdown="# corrected rollback",
                ).model_copy(
                    update={
                        "previous_engram_id": original.engram_id,
                        "expected_revision": original.revision,
                    }
                ),
            )

    assert _engram_counts(store) == before
    with store.get_sqlite_connection() as db:
        predecessor = db.execute(
            "SELECT aggregate_revision, lifecycle, eligibility FROM engrams WHERE engram_id = ?",
            (str(original.engram_id),),
        ).fetchone()
    assert predecessor is not None
    assert tuple(predecessor) == (1, "active", "provisional")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("transition", "lifecycle", "eligibility"),
    (
        ("archive", "active", "provisional"),
        ("reject", "draft", "review_required"),
    ),
)
async def test_sqlite_terminal_transition_insert_failure_rolls_back_aggregate_and_children(
    tmp_path: Path,
    transition: str,
    lifecycle: str,
    eligibility: str,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    store = SqliteBrainStore(str(tmp_path / "rollback.sqlite3"))
    cell_id = await source_cell_id(store)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "project")
    if transition == "archive":
        original = await store.curate_engram(
            subject=subject,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=engram_command(cell_id),
        )
        command = ArchiveEngramInput(
            operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision
        )
        before = _engram_counts(store)
        with _late_child_failure(store, table="engram_transitions"):
            with pytest.raises(sqlite3.IntegrityError, match="late Engram child failure"):
                await store.archive_engram(
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="project",
                    command=command,
                )
    else:
        original = await store.propose_engram(
            subject=subject,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(cell_id),
        )
        command = RejectEngramInput(
            operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision
        )
        before = _engram_counts(store)
        with _late_child_failure(store, table="engram_transitions"):
            with pytest.raises(sqlite3.IntegrityError, match="late Engram child failure"):
                await store.reject_engram(
                    tenant_id=TENANT_ID,
                    user_id=USER_ID,
                    project_id="project",
                    command=command,
                )

    assert _engram_counts(store) == before
    with store.get_sqlite_connection() as db:
        aggregate = db.execute(
            "SELECT aggregate_revision, lifecycle, eligibility FROM engrams WHERE engram_id = ?",
            (str(original.engram_id),),
        ).fetchone()
    assert aggregate is not None
    assert tuple(aggregate) == (1, lifecycle, eligibility)
