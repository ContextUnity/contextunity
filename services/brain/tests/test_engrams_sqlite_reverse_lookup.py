"""SQLite reverse-dependency lookup contracts for Engrams."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import EngramRecord
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command as _command
from services.brain.tests.engram_sqlite_test_support import proposal as _proposal
from services.brain.tests.engram_sqlite_test_support import (
    source_managed_cell as _source_managed_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyTarget,
)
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
