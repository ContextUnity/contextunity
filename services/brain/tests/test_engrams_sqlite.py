"""SQLite component proof for canonical Engram curation and replay."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    EngramRecord,
)
from contextunity.core.search_cells import SearchScope
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command as _command
from services.brain.tests.engram_sqlite_test_support import engram_counts as _engram_counts
from services.brain.tests.engram_sqlite_test_support import proposal as _proposal
from services.brain.tests.engram_sqlite_test_support import (
    source_managed_cell as _source_managed_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyTarget,
)
from contextunity.brain.engrams.provenance import provenance_from_dependencies
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_curation_persists_exact_tenant_scoped_reverse_dependencies(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source_id = UUID("00000000-0000-0000-0000-000000000101")
    source_revision_id = UUID("00000000-0000-0000-0000-000000000102")
    cell_id = UUID("00000000-0000-0000-0000-000000000103")
    content = "exact persisted reverse-index fixture"
    assert _source_managed_cell(
        store,
        content=content,
        source_id=source_id,
        source_revision_id=source_revision_id,
        cell_id=cell_id,
    ) == str(cell_id)
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=str(cell_id)),
    )
    with store.get_sqlite_connection() as db:
        row = db.execute(
            """SELECT project_id, dependency_kind, dependency_id, source_id, source_revision_id,
                      source_content_hash, source_manifest_hash, content_hash, edge_revision_id,
                      source_cell_id, target_cell_id
               FROM engram_dependencies WHERE tenant_id = ? AND engram_id = ?""",
            ("tenant-a", str(created.engram_id)),
        ).fetchone()
    assert row is not None
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    assert dict(row) == {
        "project_id": "project-a",
        "dependency_kind": "brain_cell",
        "dependency_id": str(cell_id),
        "source_id": str(source_id),
        "source_revision_id": str(source_revision_id),
        "source_content_hash": content_hash,
        "source_manifest_hash": content_hash,
        "content_hash": None,
        "edge_revision_id": None,
        "source_cell_id": None,
        "target_cell_id": None,
    }
    lookup = EngramDependencyLookup(
        project_id="project-a",
        kind=EngramDependencyKind.BRAIN_CELL,
        dependency_id=cell_id,
        source_id=source_id,
        source_revision_id=source_revision_id,
        source_content_hash=content_hash,
        source_manifest_hash=content_hash,
    )
    assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=lookup) == (
        EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),
    )
    assert await store.find_engram_dependents(tenant_id="tenant-b", lookup=lookup) == ()


@pytest.mark.asyncio
async def test_reverse_lookup_requires_all_cell_fields_project_and_orders_bounded_results(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source_id = UUID("00000000-0000-0000-0000-000000000201")
    source_revision_id = UUID("00000000-0000-0000-0000-000000000202")
    cell_id = UUID("00000000-0000-0000-0000-000000000203")
    content = "bounded reverse-index fixture"
    _source_managed_cell(
        store,
        content=content,
        source_id=source_id,
        source_revision_id=source_revision_id,
        cell_id=cell_id,
    )
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=str(cell_id)),
    )
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    lookup = EngramDependencyLookup(
        project_id="project-a",
        kind=EngramDependencyKind.BRAIN_CELL,
        dependency_id=cell_id,
        source_id=source_id,
        source_revision_id=source_revision_id,
        source_content_hash=content_hash,
        source_manifest_hash=content_hash,
    )
    assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=lookup) == (
        EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),
    )
    for mismatch in (
        replace(lookup, source_id=uuid4()),
        replace(lookup, source_revision_id=uuid4()),
        replace(lookup, source_content_hash="sha256:" + "0" * 64),
        replace(lookup, source_manifest_hash="sha256:" + "1" * 64),
    ):
        assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=mismatch) == ()

    cross_project = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-b"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-b",
        command=_command(cell_id=str(cell_id)),
    )
    assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=lookup) == (
        EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),
    )
    assert await store.find_engram_dependents(
        tenant_id="tenant-a", lookup=replace(lookup, project_id="project-b")
    ) == (
        EngramDependencyTarget(engram_id=cross_project.engram_id, revision=cross_project.revision),
    )

    ordered: list[EngramRecord] = []
    for index in range(3):
        ordered.append(
            await store.propose_engram(
                subject=engram_subject_factory("tenant-a", "user-a", "project-order"),
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-order",
                proposal=_proposal(cell_id=cell_id, markdown=f"# Ordered {index}"),
            )
        )
    order_lookup = replace(lookup, project_id="project-order")
    expected = tuple(
        sorted(
            (
                EngramDependencyTarget(engram_id=item.engram_id, revision=item.revision)
                for item in ordered
            ),
            key=lambda item: (str(item.engram_id), item.revision),
        )
    )
    assert await store.find_engram_dependents(tenant_id="tenant-a", lookup=order_lookup) == expected
    assert (
        await store.find_engram_dependents(tenant_id="tenant-a", lookup=order_lookup, limit=2)
        == expected[:2]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", (0, -1, 101))
async def test_reverse_lookup_rejects_invalid_limits(tmp_path: Path, limit: int) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    lookup = EngramDependencyLookup(
        project_id="project-a",
        kind=EngramDependencyKind.BRAIN_CELL,
        dependency_id=UUID("00000000-0000-0000-0000-000000000301"),
        source_id=UUID("00000000-0000-0000-0000-000000000302"),
        source_revision_id=UUID("00000000-0000-0000-0000-000000000303"),
        source_content_hash="sha256:" + "a" * 64,
        source_manifest_hash="sha256:" + "b" * 64,
    )
    with pytest.raises(BrainValidationError, match="limit is invalid"):
        await store.find_engram_dependents(tenant_id="tenant-a", lookup=lookup, limit=limit)


@pytest.mark.asyncio
async def test_reverse_lookup_fails_closed_for_malformed_persisted_target(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source_id = UUID("00000000-0000-0000-0000-000000000401")
    source_revision_id = UUID("00000000-0000-0000-0000-000000000402")
    cell_id = UUID("00000000-0000-0000-0000-000000000403")
    content = "malformed reverse-index target fixture"
    _source_managed_cell(
        store,
        content=content,
        source_id=source_id,
        source_revision_id=source_revision_id,
        cell_id=cell_id,
    )
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=str(cell_id)),
    )
    with store.get_sqlite_connection() as db:
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute(
            "UPDATE engram_dependencies SET engram_id = 'not-a-uuid' WHERE engram_id = ?",
            (str(created.engram_id),),
        )
    lookup = EngramDependencyLookup(
        project_id="project-a",
        kind=EngramDependencyKind.BRAIN_CELL,
        dependency_id=cell_id,
        source_id=source_id,
        source_revision_id=source_revision_id,
        source_content_hash="sha256:" + sha256(content.encode()).hexdigest(),
        source_manifest_hash="sha256:" + sha256(content.encode()).hexdigest(),
    )
    with pytest.raises(BrainValidationError, match="persisted Engram dependency lookup is invalid"):
        await store.find_engram_dependents(tenant_id="tenant-a", lookup=lookup)


def _receipt(*, visibility: str, scope_path: str | None) -> EngramDependencyReceipt:
    return EngramDependencyReceipt.model_validate(
        {
            "cell_id": str(uuid4()),
            "content_hash": "sha256:" + "a" * 64,
            "source_id": str(uuid4()),
            "source_revision_id": str(uuid4()),
            "manifest_hash": "sha256:" + "b" * 64,
            "scope_path": scope_path,
            "visibility": visibility,
            "owner_user_id": "user-a" if visibility == "private" else None,
        }
    )


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("private", "tenant", "private"),
        ("private", "public", "private"),
        ("tenant", "public", "tenant"),
    ],
)
def test_provenance_visibility_is_the_most_restrictive_intersection(
    left: str, right: str, expected: str
) -> None:
    provenance = provenance_from_dependencies(
        (
            _receipt(visibility=left, scope_path="project.alpha"),
            _receipt(visibility=right, scope_path="project.alpha"),
        )
    )

    assert provenance.visibility == expected
    assert provenance.scope == SearchScope(mode="exact", path="project.alpha")


@pytest.mark.parametrize(
    "left_path,right_path",
    [("project.alpha", "project.beta"), ("project.alpha", "other.beta")],
)
def test_provenance_rejects_scope_unions(left_path: str | None, right_path: str | None) -> None:
    with pytest.raises(ValueError, match="compatible scope paths"):
        provenance_from_dependencies(
            (
                _receipt(visibility="tenant", scope_path=left_path),
                _receipt(visibility="tenant", scope_path=right_path),
            )
        )


def test_provenance_retains_equal_and_all_none_scopes() -> None:
    exact = provenance_from_dependencies(
        (
            _receipt(visibility="tenant", scope_path="project.alpha"),
            _receipt(visibility="tenant", scope_path="project.alpha"),
        )
    )
    tenant = provenance_from_dependencies(
        (
            _receipt(visibility="tenant", scope_path=None),
            _receipt(visibility="tenant", scope_path=None),
        )
    )

    assert exact.scope == SearchScope(mode="exact", path="project.alpha")
    assert tenant.scope == SearchScope(mode="tenant")


@pytest.mark.asyncio
async def test_curate_replay_conflict_and_get_use_one_sqlite_transaction(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    command = _command(cell_id=cell_id)

    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    replayed = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )

    assert created == replayed
    assert created.governance_state.value == "provisional"
    assert created.effective_confidence == 0.5
    assert (
        await store.get_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        == created
    )

    with pytest.raises(BrainValidationError, match="different request"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command.model_copy(update={"markdown": "# changed\n"}),
        )


@pytest.mark.asyncio
async def test_replay_oracle_is_bound_to_exact_actor_and_project(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    command = _command(cell_id=cell_id)
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    counts = _engram_counts(store, tenant_id="tenant-a")

    for peer_user, peer_project in (("user-b", "project-a"), ("user-a", "project-b")):
        for replay in (command, command.model_copy(update={"markdown": "# changed\n"})):
            with pytest.raises(BrainValidationError, match="accepted Engram replay is unavailable"):
                await store.curate_engram(
                    subject=engram_subject_factory("tenant-a", peer_user, peer_project),
                    tenant_id="tenant-a",
                    user_id=peer_user,
                    project_id=peer_project,
                    command=replay,
                )
            assert _engram_counts(store, tenant_id="tenant-a") == counts

    assert (
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command,
        )
        == created
    )
    with pytest.raises(BrainValidationError, match="different request"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command.model_copy(update={"markdown": "# changed\n"}),
        )
    assert _engram_counts(store, tenant_id="tenant-a") == counts


@pytest.mark.asyncio
async def test_correction_requires_supersession_and_dedup_is_subject_bound(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    command = _command(cell_id=cell_id)
    original = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    correction = command.model_copy(update={"operation_id": uuid4(), "markdown": "# Corrected"})
    with pytest.raises(BrainValidationError):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=correction,
        )
    distinct = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-b", "project-b"),
        tenant_id="tenant-a",
        user_id="user-b",
        project_id="project-b",
        command=command.model_copy(update={"operation_id": uuid4()}),
    )
    assert distinct.engram_id != original.engram_id
    replacement = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=correction.model_copy(
            update={
                "previous_engram_id": original.engram_id,
                "expected_revision": original.revision,
            }
        ),
    )
    assert replacement.engram_id != original.engram_id


@pytest.mark.asyncio
async def test_supersession_advances_old_aggregate_and_leaves_one_durable_link(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    original = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=cell_id),
    )
    successor = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(
            cell_id=cell_id,
            markdown="# Corrected topology\n",
            previous_engram_id=original.engram_id,
            expected_revision=original.revision,
        ),
    )

    with store.get_sqlite_connection() as db:
        aggregate = db.execute(
            "SELECT aggregate_revision, lifecycle, eligibility FROM engrams WHERE engram_id = ?",
            (str(original.engram_id),),
        ).fetchone()
        transition = db.execute(
            "SELECT transition, expected_revision, revision, successor_engram_id "
            "FROM engram_transitions WHERE engram_id = ?",
            (str(original.engram_id),),
        ).fetchone()
    assert aggregate is not None
    assert tuple(aggregate) == (2, "superseded", "provisional")
    assert transition is not None
    assert tuple(transition) == ("supersede", 1, 2, str(successor.engram_id))
    with store.get_sqlite_connection() as db:
        dependency_ids = tuple(
            row["engram_id"]
            for row in db.execute(
                "SELECT DISTINCT engram_id FROM engram_dependencies ORDER BY engram_id"
            ).fetchall()
        )
    assert dependency_ids == tuple(sorted((str(original.engram_id), str(successor.engram_id))))
    history = await store.get_engram_history(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(),
    )
    assert history[-1].successor_engram_id == successor.engram_id


@pytest.mark.asyncio
async def test_stale_supersession_cas_leaves_no_successor_or_history_row(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    original = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=cell_id),
    )
    before = _engram_counts(store, tenant_id="tenant-a")

    with pytest.raises(BrainValidationError, match="revision conflict"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(
                cell_id=cell_id,
                markdown="# stale correction\n",
                previous_engram_id=original.engram_id,
                expected_revision=original.revision + 1,
            ),
        )

    assert _engram_counts(store, tenant_id="tenant-a") == before
    with store.get_sqlite_connection() as db:
        transition_count = db.execute("SELECT COUNT(*) FROM engram_transitions").fetchone()
    assert transition_count is not None
    assert transition_count[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("new_scope", "old_user"),
    [(None, None), ("project.beta", None), ("project.alpha", "user-a")],
)
async def test_supersession_cannot_expand_scope_or_visibility(
    tmp_path: Path,
    new_scope: str | None,
    old_user: str | None,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    original_cell = _source_managed_cell(store, scope_path="project.alpha", user_id=old_user)
    original = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=original_cell),
    )
    new_cell = _source_managed_cell(store, scope_path=new_scope)
    with pytest.raises(BrainValidationError):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(
                cell_id=new_cell,
                previous_engram_id=original.engram_id,
                expected_revision=original.revision,
            ),
        )
    assert (
        await store.get_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(original.engram_id),
        )
        == original
    )


@pytest.mark.asyncio
async def test_persisted_markdown_tampering_cannot_be_read(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    original = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=cell_id),
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_revisions SET markdown = ? WHERE engram_id = ?",
            ("tampered bytes", str(original.engram_id)),
        )
    with pytest.raises(BrainValidationError):
        await store.get_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(original.engram_id),
        )


@pytest.mark.asyncio
async def test_curate_uses_current_manifest_not_historical_active_revision(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    with store.get_sqlite_connection() as db:
        source_id = str(
            db.execute("SELECT source_id FROM cells WHERE id = ?", (cell_id,)).fetchone()[0]
        )
        revision_id = str(uuid4())
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) SELECT ?, source_id, tenant_id, 2, ?, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, 0 FROM cell_source_revisions WHERE source_id = ?",
            (revision_id, str(uuid4()), source_id),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE source_id = ?",
            (revision_id, source_id),
        )

    with pytest.raises(BrainValidationError, match="current through its source manifest"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(cell_id=cell_id),
        )


@pytest.mark.asyncio
async def test_currentness_rechecks_linked_and_evidence_only_cells_on_read(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    linked_cell = _source_managed_cell(store, scope_path="project.alpha")
    evidence_cell = _source_managed_cell(store, scope_path="project.alpha")
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(
            cell_id=linked_cell, evidence_refs=[{"kind": "brain_cell", "id": evidence_cell}]
        ),
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cell_sources SET state = 'deleted' WHERE tenant_id = ? AND source_id = (SELECT source_id FROM cells WHERE id = ?)",
            ("tenant-a", evidence_cell),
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
    assert (
        await store.query_engrams(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_source_head_advance_removes_previously_curated_markdown(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store)
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=cell_id),
    )
    with store.get_sqlite_connection() as db:
        source_id = str(
            db.execute("SELECT source_id FROM cells WHERE id = ?", (cell_id,)).fetchone()[0]
        )
        revision_id = str(uuid4())
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) SELECT ?, source_id, tenant_id, 2, ?, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, 0 FROM cell_source_revisions WHERE source_id = ?",
            (revision_id, str(uuid4()), source_id),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE source_id = ?",
            (revision_id, source_id),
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
    assert (
        await store.query_engrams(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_provenance_is_scoped_subject_bound_and_replay_cannot_leak(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    cell_id = _source_managed_cell(store, scope_path="project.alpha", user_id="user-a")
    command = _command(cell_id=cell_id)
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )

    assert created.scope_path == "project.alpha"
    assert created.visibility == "private"
    assert (
        await store.get_engram(
            subject=engram_subject_factory("tenant-a", "user-b", "project-a"),
            tenant_id="tenant-a",
            user_id="user-b",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        is None
    )
    assert (
        await store.get_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-b"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-b",
            engram_id=str(created.engram_id),
        )
        is None
    )
    with pytest.raises(BrainValidationError, match="replay is unavailable"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-b", "project-a"),
            tenant_id="tenant-a",
            user_id="user-b",
            project_id="project-a",
            command=command,
        )
    assert (
        await store.query_engrams(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(scope=SearchScope(mode="exact", path="project.beta")),
        )
        == ()
    )


@pytest.mark.asyncio
async def test_curation_intersects_visibility_and_rejects_scope_unions(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    private_cell = _source_managed_cell(store, scope_path="project.alpha", user_id="user-a")
    tenant_cell = _source_managed_cell(store, scope_path="project.alpha")
    created = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(
            cell_id=private_cell, evidence_refs=[{"kind": "brain_cell", "id": tenant_cell}]
        ),
    )
    sibling_cell = _source_managed_cell(store, scope_path="project.beta")
    unscoped_cell = _source_managed_cell(store)

    assert created.visibility == "private"
    assert created.scope_path == "project.alpha"
    assert (
        await store.query_engrams(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(scope=SearchScope(mode="exact", path="project.alpha.child")),
        )
        == ()
    )
    with pytest.raises(BrainValidationError, match="dependency receipt is invalid"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(
                cell_id=private_cell, evidence_refs=[{"kind": "brain_cell", "id": sibling_cell}]
            ),
        )
    with pytest.raises(BrainValidationError, match="content hash"):
        await store.curate_engram(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(
                cell_id=private_cell, evidence_refs=[{"kind": "brain_cell", "id": unscoped_cell}]
            ),
        )


@pytest.mark.asyncio
async def test_operator_gate_rejects_before_any_storage_write(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    curator = EngramCurator(
        storage=store, settings=EngramPolicySettings(enabled=False, policy_version="v1")
    )
    cell_id = _source_managed_cell(store)

    with pytest.raises(BrainValidationError, match="disabled"):
        await curator.curate_engram_candidate(
            subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_command(cell_id=cell_id),
        )
    with store.get_sqlite_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM engrams").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_same_markdown_rejects_distinct_kind_and_immutable_manifest_receipts(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    first_cell = _source_managed_cell(store, content="first", scope_path="project.alpha")
    second_cell = _source_managed_cell(store, content="second", scope_path="project.beta")
    first = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=first_cell),
    )
    corrected = await store.curate_engram(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(
            cell_id=first_cell, previous_engram_id=first.engram_id, expected_revision=first.revision
        ),
    )
    for command in (
        _command(cell_id=first_cell, kind=EngramKind.RUNBOOK),
        _command(cell_id=second_cell),
    ):
        with pytest.raises(BrainValidationError, match="content hash"):
            await store.curate_engram(
                subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                command=command,
            )
    assert corrected.engram_id != first.engram_id


@pytest.mark.asyncio
async def test_sqlite_curation_rejects_mismatched_verified_subject_for_new_and_replay(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "subject.sqlite3"))
    command = _command(cell_id=_source_managed_cell(store))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    before = _engram_counts(store, tenant_id="tenant-a")
    mismatch = engram_subject_factory("tenant-a", "user-b", "project-a")

    for candidate in (command, command.model_copy(update={"operation_id": uuid4()})):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await store.curate_engram(
                subject=mismatch,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                command=candidate,
            )
        assert _engram_counts(store, tenant_id="tenant-a") == before


@pytest.mark.asyncio
async def test_sqlite_read_and_query_revalidate_with_the_verified_subject(
    tmp_path: Path,
    engram_subject_factory: EngramSubjectFactory,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "read-subject.sqlite3"))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    created = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(cell_id=_source_managed_cell(store)),
    )

    assert (
        await store.get_engram(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            engram_id=str(created.engram_id),
        )
        == created
    )
    assert await store.query_engrams(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        query=EngramQuery(),
    ) == (created,)
