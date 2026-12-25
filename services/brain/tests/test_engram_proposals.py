"""SQLite component proof for review-required Engram proposals."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import (
    EngramEvidenceUuidRef,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
)
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import (
    TENANT_ID,
    USER_ID,
    advance_edge,
    advance_source_cell,
    create_edge,
    delete_source_cell,
    source_cell,
    source_cell_id,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _proposal(
    cell_id: UUID, *, operation_id: UUID | None = None, markdown: str = "# review draft"
) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def _engram_counts(store: SqliteBrainStore) -> tuple[int, int, int, int, int, int, int]:
    """Read every canonical Engram aggregate table from the component store."""
    with store.get_sqlite_connection() as db:
        counts = tuple(
            int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in (
                "engrams",
                "engram_revisions",
                "engram_links",
                "engram_evidence",
                "engram_dependencies",
                "engram_replays",
                "engram_transitions",
            )
        )
    assert len(counts) == 7
    return counts[0], counts[1], counts[2], counts[3], counts[4], counts[5], counts[6]


@pytest.mark.asyncio
async def test_proposal_is_a_durable_draft_but_default_reads_hide_it(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    db_path = str(tmp_path / "proposals.sqlite3")
    store = SqliteBrainStore(db_path=db_path, vector_dim=8)
    cell_id = await source_cell_id(store)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(cell_id)

    created = await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    second = await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=_proposal(cell_id),
    )
    reopened_curator = EngramCurator(
        storage=SqliteBrainStore(db_path=db_path, vector_dim=8),
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
    )
    replayed = await reopened_curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )

    assert replayed == created
    assert second.engram_id != created.engram_id
    assert created.materialization_state == "draft"
    assert created.governance_state == "review_required"
    assert created.eligibility.eligible is False
    assert created.eligibility.reason == "review_required"
    assert (
        await store.get_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await store.query_engrams(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            query=EngramQuery(),
        )
        == ()
    )
    with pytest.raises(BrainValidationError, match="different request"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=_proposal(cell_id, operation_id=proposal.operation_id, markdown="# changed"),
        )


@pytest.mark.asyncio
async def test_proposal_denies_foreign_private_source_without_a_write(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-denial.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )

    before = _engram_counts(store)
    with pytest.raises(BrainValidationError, match="not visible"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, "other-user", "platform"),
            tenant_id=TENANT_ID,
            user_id="other-user",
            project_id="platform",
            proposal=_proposal(cell_id),
        )

    assert _engram_counts(store) == before


@pytest.mark.asyncio
async def test_same_digest_replay_denies_stale_source_head_without_mutation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(
        db_path=str(tmp_path / "proposal-source-advance.sqlite3"), vector_dim=8
    )
    source = await source_cell(store)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(source.cell_id)
    await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )

    await advance_source_cell(store, source)
    before_replay = _engram_counts(store)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert _engram_counts(store) == before_replay


@pytest.mark.asyncio
async def test_proposal_rejects_mismatched_verified_subject_for_new_and_replay(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-subject.sqlite3"), vector_dim=8)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(await source_cell_id(store))
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")
    await curator.propose_engram(
        subject=subject,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    before = _engram_counts(store)
    mismatch = engram_subject_factory(TENANT_ID, "different-user", "platform")

    for candidate in (proposal, proposal.model_copy(update={"operation_id": uuid4()})):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await curator.propose_engram(
                subject=mismatch,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                proposal=candidate,
            )
        assert _engram_counts(store) == before


@pytest.mark.asyncio
async def test_proposal_replay_hides_operation_and_digest_from_tenant_peers(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-oracle.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(cell_id)
    created = await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )
    baseline = _engram_counts(store)
    for user_id, project_id in (("peer-user", "platform"), (USER_ID, "other-project")):
        messages: list[str] = []
        for candidate in (
            proposal,
            _proposal(cell_id, operation_id=proposal.operation_id, markdown="# changed"),
        ):
            with pytest.raises(BrainValidationError) as exc_info:
                await curator.propose_engram(
                    subject=engram_subject_factory(TENANT_ID, user_id, project_id),
                    tenant_id=TENANT_ID,
                    user_id=user_id,
                    project_id=project_id,
                    proposal=candidate,
                )
            messages.append(str(exc_info.value))
            assert _engram_counts(store) == baseline
        assert messages[0] == messages[1] == "accepted Engram replay is unavailable"
    assert (
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
        == created
    )
    with pytest.raises(BrainValidationError, match="different request"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=_proposal(cell_id, operation_id=proposal.operation_id, markdown="# changed"),
        )


@pytest.mark.asyncio
async def test_same_digest_replay_denies_deleted_source_without_mutation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-source-delete.sqlite3"), vector_dim=8)
    source = await source_cell(store)
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(source.cell_id)
    await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )

    await delete_source_cell(store, source)
    before_replay = _engram_counts(store)
    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert _engram_counts(store) == before_replay

    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal.model_copy(update={"operation_id": uuid4()}),
        )
    assert _engram_counts(store) == before_replay


@pytest.mark.asyncio
async def test_same_digest_replay_denies_stale_edge_head_without_mutation(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal-edge-advance.sqlite3"), vector_dim=8)
    source = await source_cell(store, user_id=None, visibility="tenant")
    target = await source_cell(store, user_id=None, visibility="tenant")
    edge = await create_edge(
        store, tenant_id=TENANT_ID, source_cell_id=source.cell_id, target_cell_id=target.cell_id
    )
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=True, policy_version="test/v1")
    )
    proposal = _proposal(source.cell_id).model_copy(
        update={"evidence_refs": (edge.evidence_ref(),)}
    )
    await curator.propose_engram(
        subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        proposal=proposal,
    )

    await advance_edge(store, edge)
    before_replay = _engram_counts(store)
    with pytest.raises(BrainValidationError, match="CellEdge evidence"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal,
        )
    assert _engram_counts(store) == before_replay

    with pytest.raises(BrainValidationError, match="CellEdge evidence"):
        await curator.propose_engram(
            subject=engram_subject_factory(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            proposal=proposal.model_copy(update={"operation_id": uuid4()}),
        )
    assert _engram_counts(store) == before_replay
