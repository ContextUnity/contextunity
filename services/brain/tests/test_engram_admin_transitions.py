"""SQLite component proof for internal terminal Engram curation transitions."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
    RejectEngramInput,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore

TENANT_ID = "tenant-a"
USER_ID = "user-a"


def _curator(store: SqliteBrainStore) -> EngramCurator:
    return EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )


type EngramSubjectFactory = Callable[[str, str, str], EngramVerifiedSubject]


def _command(cell_id: UUID) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# terminal transition\n",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def _proposal(cell_id: UUID) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# review-required transition\n",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def _transition_count(store: SqliteBrainStore) -> int:
    with store.get_sqlite_connection() as db:
        row = db.execute("SELECT COUNT(*) FROM engram_transitions").fetchone()
    assert row is not None
    return int(row[0])


async def _source_cell_id(store: SqliteBrainStore) -> UUID:
    source_key = f"terminal-transition-{uuid4().hex}"
    scope_path = f"terminal.transitions.{source_key.replace('-', '_')}"
    await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=TENANT_ID, user_id=USER_ID),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=source_key,
                source_uri=f"source://{source_key}",
                kind="knowledge",
            ),
            scope_path=scope_path,
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="source",
                    search_text="terminal transition source",
                    title="source.md",
                    payload={"filename": "source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [cell] = await store.query_cells(tenant_id=TENANT_ID, scope_path=scope_path)
    return UUID(str(cell["id"]))


@pytest.mark.asyncio
@pytest.mark.parametrize("draft", (False, True))
async def test_archive_is_terminal_metadata_only_and_hides_normal_reads(
    tmp_path: Path, draft: bool, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "archive.sqlite3"))
    curator = _curator(store)
    cell_id = await _source_cell_id(store)
    if draft:
        created = await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            proposal=_proposal(cell_id),
        )
    else:
        created = await curator.curate_engram_candidate(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=_command(cell_id),
        )

    archived = await curator.archive_engram(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=ArchiveEngramInput(
            operation_id=uuid4(), engram_id=created.engram_id, expected_revision=created.revision
        ),
    )

    assert archived.revision == created.revision + 1
    assert archived.materialization_state.value == "archived"
    assert (
        await curator.get_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            engram_id=str(created.engram_id),
            scope=created.provenance.scope,
        )
        is None
    )
    assert (
        await curator.query_engrams(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )
    with store.get_sqlite_connection() as db:
        columns = {str(row[1]) for row in db.execute("PRAGMA table_info(engram_transitions)")}
        transition = db.execute(
            "SELECT transition, revision, expected_revision FROM engram_transitions"
        ).fetchone()
    assert columns.isdisjoint({"markdown", "evidence", "source_hash", "provenance"})
    assert transition is not None
    assert tuple(transition) == ("archive", archived.revision, created.revision)


@pytest.mark.asyncio
async def test_reject_requires_draft_and_conflicts_do_not_mutate(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "reject.sqlite3"))
    curator = _curator(store)
    cell_id = await _source_cell_id(store)
    active = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(cell_id),
    )
    draft = await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        proposal=_proposal(cell_id),
    )
    before = _transition_count(store)

    for command in (
        RejectEngramInput(operation_id=uuid4(), engram_id=active.engram_id, expected_revision=1),
        RejectEngramInput(operation_id=uuid4(), engram_id=draft.engram_id, expected_revision=2),
    ):
        with pytest.raises(BrainValidationError):
            await curator.reject_engram(
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="project",
                command=command,
            )
        assert _transition_count(store) == before

    rejected = await curator.reject_engram(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=RejectEngramInput(
            operation_id=uuid4(), engram_id=draft.engram_id, expected_revision=1
        ),
    )
    assert rejected.materialization_state.value == "rejected"
    assert _transition_count(store) == before + 1


@pytest.mark.asyncio
async def test_terminal_transition_is_subject_bound_and_replay_digest_bound(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "replay.sqlite3"))
    curator = _curator(store)
    cell_id = await _source_cell_id(store)
    created = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(cell_id),
    )
    command = ArchiveEngramInput(
        operation_id=uuid4(), engram_id=created.engram_id, expected_revision=1
    )

    for user_id, project_id in (("other-user", "project"), (USER_ID, "other-project")):
        with pytest.raises(BrainValidationError, match="unavailable"):
            await curator.archive_engram(
                tenant_id=TENANT_ID,
                user_id=user_id,
                project_id=project_id,
                command=command,
            )
        assert _transition_count(store) == 0

    archived = await curator.archive_engram(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=command,
    )
    assert (
        await curator.archive_engram(
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=command,
        )
        == archived
    )
    with pytest.raises(BrainValidationError, match="different request"):
        await curator.archive_engram(
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            command=command.model_copy(update={"expected_revision": 2}),
        )
    assert _transition_count(store) == 1


@pytest.mark.asyncio
async def test_internal_history_is_bounded_subject_scoped_and_metadata_only(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "history.sqlite3"))
    curator = _curator(store)
    cell_id = await _source_cell_id(store)
    original = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(cell_id),
    )
    successor = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=_command(cell_id).model_copy(
            update={
                "markdown": "# corrected terminal transition\n",
                "previous_engram_id": original.engram_id,
                "expected_revision": original.revision,
            }
        ),
    )

    history = await store.get_engram_history(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(),
    )

    assert [(entry.transition, entry.aggregate_revision) for entry in history] == [
        ("create", 1),
        ("supersede", 2),
    ]
    assert history[1].previous_aggregate_revision == 1
    assert history[1].previous_materialization_state is not None
    assert history[1].previous_materialization_state.value == "active"
    assert history[1].materialization_state.value == "superseded"
    assert history[1].successor_engram_id == successor.engram_id
    assert set(history[1].model_dump()).isdisjoint(
        {"markdown", "evidence_refs", "provenance", "source_hash"}
    )
    for user_id, project_id in (("other-user", "project"), (USER_ID, "other-project")):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await store.get_engram_history(
                subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
                tenant_id=TENANT_ID,
                user_id=user_id,
                project_id=project_id,
                engram_id=str(original.engram_id),
                query=EngramHistoryQuery(),
            )
    assert (
        await store.get_engram_history(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            engram_id=str(original.engram_id),
            query=EngramHistoryQuery(),
        )
        == history
    )
    assert (
        await store.get_engram_history(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            engram_id=str(uuid4()),
            query=EngramHistoryQuery(),
        )
        == ()
    )
    assert await store.get_engram_history(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(limit=1),
    ) == (history[0],)


@pytest.mark.asyncio
async def test_internal_history_rejects_duplicate_creation_replay_without_mutation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "history-corruption.sqlite3"))
    curator = _curator(store)
    cell_id = await _source_cell_id(store)
    command = _command(cell_id)
    created = await curator.curate_engram_candidate(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="project",
        command=command,
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            """INSERT INTO engram_replays
               (tenant_id, operation_id, request_digest, engram_id, revision)
               VALUES (?, ?, ?, ?, 1)""",
            (
                TENANT_ID,
                str(uuid4()),
                command.canonical_digest(),
                str(created.engram_id),
            ),
        )
        replay_count = db.execute(
            "SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ? AND engram_id = ?",
            (TENANT_ID, str(created.engram_id)),
        ).fetchone()
    assert replay_count is not None
    assert replay_count[0] == 2

    with pytest.raises(BrainValidationError, match="creation history is invalid"):
        await store.get_engram_history(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "project"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="project",
            engram_id=str(created.engram_id),
            query=EngramHistoryQuery(),
        )

    with store.get_sqlite_connection() as db:
        replay_count_after = db.execute(
            "SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ? AND engram_id = ?",
            (TENANT_ID, str(created.engram_id)),
        ).fetchone()
    assert replay_count_after == replay_count
