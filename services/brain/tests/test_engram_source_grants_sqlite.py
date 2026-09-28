"""SQLite proofs for Brain-owned Engram source-grant authority."""

from __future__ import annotations

import asyncio
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import UUID

import pytest
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_sources import (
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SetTenantEngramAuthorityInput,
)
from services.brain.tests.engram_sqlite_test_support import (
    seed_current_cell_edge,
    source_managed_cell,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_project_grant_is_exact_current_and_revoke_is_revisioned(tmp_path: Path) -> None:
    """Grant and revoke preserve source pins and reject stale compare-and-swap requests."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000001")
    revision_id = UUID("00000000-0000-4000-8000-000000000002")
    source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    grant = GrantEngramSourceInput(
        tenant_id="tenant-a",
        audience_kind="project",
        audience_id="project-a",
        source_kind="cell_source",
        source_id=str(source_id),
        source_revision_id=str(revision_id),
        expected_revision=0,
    )

    accepted = await store.grant_engram_source(
        command=grant, actor_user_id="user-a", actor_project_id="project-a"
    )
    revoked = await store.revoke_engram_source_grant(
        command=RevokeEngramSourceGrantInput.model_validate(
            {**grant.model_dump(), "expected_revision": 1}
        ),
        actor_user_id="user-a",
        actor_project_id="project-a",
    )

    assert accepted.state == "active"
    assert len(accepted.source_pins) == 1
    assert revoked.state == "revoked"
    assert revoked.current_revision == 2
    with pytest.raises(BrainValidationError, match="revision conflict"):
        await store.grant_engram_source(
            command=grant, actor_user_id="user-a", actor_project_id="project-a"
        )


@pytest.mark.asyncio
async def test_source_grant_rejects_wrong_project_and_tenant_publisher(tmp_path: Path) -> None:
    """Project and Tenant audiences never widen beyond their verified publisher binding."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000011")
    revision_id = UUID("00000000-0000-4000-8000-000000000012")
    source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    project_grant = GrantEngramSourceInput(
        tenant_id="tenant-a",
        audience_kind="project",
        audience_id="project-a",
        source_kind="cell_source",
        source_id=str(source_id),
        source_revision_id=str(revision_id),
        expected_revision=0,
    )

    with pytest.raises(BrainValidationError, match="exact project binding"):
        await store.grant_engram_source(
            command=project_grant, actor_user_id="user-a", actor_project_id="project-b"
        )

    authority = await store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id="tenant-a", publisher_project_id="project-a", expected_revision=0
        ),
        actor_user_id="admin-a",
        actor_project_id="admin-project",
    )
    tenant_grant = GrantEngramSourceInput.model_validate(
        {**project_grant.model_dump(), "audience_kind": "tenant", "audience_id": "tenant-a"}
    )

    assert authority.revision == 1
    with pytest.raises(BrainValidationError, match="current publisher"):
        await store.grant_engram_source(
            command=tenant_grant, actor_user_id="user-b", actor_project_id="project-b"
        )


@pytest.mark.asyncio
async def test_project_grant_rejects_private_user_source(tmp_path: Path) -> None:
    """Project audiences never turn a user-owned source into model-visible evidence."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000021")
    revision_id = UUID("00000000-0000-4000-8000-000000000022")
    source_managed_cell(
        store, user_id="user-private", source_id=source_id, source_revision_id=revision_id
    )
    command = GrantEngramSourceInput(
        tenant_id="tenant-a",
        audience_kind="project",
        audience_id="project-a",
        source_kind="cell_source",
        source_id=str(source_id),
        source_revision_id=str(revision_id),
        expected_revision=0,
    )

    with pytest.raises(BrainValidationError, match="exact current source revision"):
        await store.grant_engram_source(
            command=command, actor_user_id="user-a", actor_project_id="project-a"
        )


@pytest.mark.asyncio
async def test_two_store_first_write_cas_allows_only_one_authority_writer(tmp_path: Path) -> None:
    """Concurrent SQLite authority writers serialize the initial revision."""
    path = str(tmp_path / "brain.sqlite")
    first = SqliteBrainStore(path)
    second = SqliteBrainStore(path)
    barrier = Barrier(2, timeout=5)

    def write_authority(store: SqliteBrainStore, publisher_project_id: str) -> object:
        barrier.wait()
        try:
            return asyncio.run(
                store.set_tenant_engram_authority(
                    command=SetTenantEngramAuthorityInput(
                        tenant_id="tenant-a",
                        publisher_project_id=publisher_project_id,
                        expected_revision=0,
                    ),
                    actor_user_id="admin-a",
                    actor_project_id="admin-project",
                )
            )
        except BrainValidationError as exc:
            return exc

    outcomes = await asyncio.gather(
        asyncio.to_thread(write_authority, first, "project-a"),
        asyncio.to_thread(write_authority, second, "project-b"),
    )

    assert sum(not isinstance(outcome, BrainValidationError) for outcome in outcomes) == 1
    assert (
        sum(
            isinstance(outcome, BrainValidationError) and "revision conflict" in str(outcome)
            for outcome in outcomes
        )
        == 1
    )


@pytest.mark.asyncio
async def test_two_store_first_write_cas_allows_only_one_grant_writer(tmp_path: Path) -> None:
    """Concurrent SQLite grant writers serialize the initial grant revision."""
    path = str(tmp_path / "brain.sqlite")
    first = SqliteBrainStore(path)
    second = SqliteBrainStore(path)
    source_id = UUID("00000000-0000-4000-8000-000000000031")
    revision_id = UUID("00000000-0000-4000-8000-000000000032")
    source_managed_cell(first, source_id=source_id, source_revision_id=revision_id)
    barrier = Barrier(2, timeout=5)

    def write_grant(store: SqliteBrainStore, actor_user_id: str) -> object:
        barrier.wait()
        try:
            return asyncio.run(
                store.grant_engram_source(
                    command=GrantEngramSourceInput(
                        tenant_id="tenant-a",
                        audience_kind="project",
                        audience_id="project-a",
                        source_kind="cell_source",
                        source_id=str(source_id),
                        source_revision_id=str(revision_id),
                        expected_revision=0,
                    ),
                    actor_user_id=actor_user_id,
                    actor_project_id="project-a",
                )
            )
        except BrainValidationError as exc:
            return exc

    outcomes = await asyncio.gather(
        asyncio.to_thread(write_grant, first, "user-a"),
        asyncio.to_thread(write_grant, second, "user-b"),
    )

    assert sum(not isinstance(outcome, BrainValidationError) for outcome in outcomes) == 1
    assert (
        sum(
            isinstance(outcome, BrainValidationError) and "revision conflict" in str(outcome)
            for outcome in outcomes
        )
        == 1
    )


@pytest.mark.asyncio
async def test_revoke_survives_deleted_source_using_persisted_receipt(tmp_path: Path) -> None:
    """An immutable active grant remains revocable after its source is deleted."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000041")
    revision_id = UUID("00000000-0000-4000-8000-000000000042")
    source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    grant = GrantEngramSourceInput(
        tenant_id="tenant-a",
        audience_kind="project",
        audience_id="project-a",
        source_kind="cell_source",
        source_id=str(source_id),
        source_revision_id=str(revision_id),
        expected_revision=0,
    )
    await store.grant_engram_source(
        command=grant, actor_user_id="user-a", actor_project_id="project-a"
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cell_sources SET state = 'deleted' WHERE tenant_id = ? AND source_id = ?",
            ("tenant-a", str(source_id)),
        )

    revoked = await store.revoke_engram_source_grant(
        command=RevokeEngramSourceGrantInput.model_validate(
            {**grant.model_dump(), "expected_revision": 1}
        ),
        actor_user_id="user-a",
        actor_project_id="project-a",
    )

    assert revoked.state == "revoked"
    assert revoked.current_revision == 2


@pytest.mark.asyncio
async def test_edge_grant_rejects_orphan_endpoint_outside_source_manifest(tmp_path: Path) -> None:
    """CellEdge grants require endpoint Cells to remain in their current source manifests."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000051")
    revision_id = UUID("00000000-0000-4000-8000-000000000052")
    source_cell_id = source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    target_cell_id = "00000000-0000-4000-8000-000000000053"
    target_content = "orphan current-source cell"
    with store.get_sqlite_connection() as db:
        db.execute(
            """INSERT INTO cells (
                id, tenant_id, user_id, cell_kind, source_type, source_id, source_revision_id,
                source_record_key, content, content_hash, scope_path, visibility
            ) VALUES (?, ?, NULL, 'document', 'manual', ?, ?, 'fixture:orphan', ?, ?, NULL, 'tenant')""",
            (
                target_cell_id,
                "tenant-a",
                str(source_id),
                str(revision_id),
                target_content,
                "sha256:" + sha256(target_content.encode()).hexdigest(),
            ),
        )
    seed_current_cell_edge(store, source_cell_id=source_cell_id, target_cell_id=target_cell_id)
    with store.get_sqlite_connection() as db:
        edge = db.execute(
            "SELECT edge_id, current_revision_id FROM cell_edges WHERE tenant_id = ?", ("tenant-a",)
        ).fetchone()
        assert edge is not None

    with pytest.raises(BrainValidationError, match="endpoint is not current"):
        await store.grant_engram_source(
            command=GrantEngramSourceInput(
                tenant_id="tenant-a",
                audience_kind="project",
                audience_id="project-a",
                source_kind="cell_edge_revision",
                source_id=str(edge["edge_id"]),
                source_revision_id=str(edge["current_revision_id"]),
                expected_revision=0,
            ),
            actor_user_id="user-a",
            actor_project_id="project-a",
        )


@pytest.mark.asyncio
async def test_source_eligibility_rechecks_project_grant_currentness(tmp_path: Path) -> None:
    """Eligibility fails closed for another Project or a retired current source."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000061")
    revision_id = UUID("00000000-0000-4000-8000-000000000062")
    source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    await store.grant_engram_source(
        command=GrantEngramSourceInput(
            tenant_id="tenant-a",
            audience_kind="project",
            audience_id="project-a",
            source_kind="cell_source",
            source_id=str(source_id),
            source_revision_id=str(revision_id),
            expected_revision=0,
        ),
        actor_user_id="user-a",
        actor_project_id="project-a",
    )
    audience = ProjectEngramAudience(kind="project", tenant_id="tenant-a", project_id="project-a")

    assert await store.check_engram_source_eligibility(
        audience=audience, producer_project_id="project-a"
    )
    assert not await store.check_engram_source_eligibility(
        audience=audience, producer_project_id="project-b"
    )
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE cell_sources SET state = 'deleted' WHERE tenant_id = ? AND source_id = ?",
            ("tenant-a", str(source_id)),
        )
    assert not await store.check_engram_source_eligibility(
        audience=audience, producer_project_id="project-a"
    )


@pytest.mark.asyncio
async def test_source_eligibility_rechecks_tenant_authority_revision(tmp_path: Path) -> None:
    """A tenant grant stops being eligible when its publisher authority advances."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite"))
    source_id = UUID("00000000-0000-4000-8000-000000000071")
    revision_id = UUID("00000000-0000-4000-8000-000000000072")
    source_managed_cell(store, source_id=source_id, source_revision_id=revision_id)
    authority = SetTenantEngramAuthorityInput(
        tenant_id="tenant-a", publisher_project_id="project-a", expected_revision=0
    )
    await store.set_tenant_engram_authority(
        command=authority, actor_user_id="admin-a", actor_project_id="admin-project"
    )
    await store.grant_engram_source(
        command=GrantEngramSourceInput(
            tenant_id="tenant-a",
            audience_kind="tenant",
            audience_id="tenant-a",
            source_kind="cell_source",
            source_id=str(source_id),
            source_revision_id=str(revision_id),
            expected_revision=0,
        ),
        actor_user_id="user-a",
        actor_project_id="project-a",
    )
    audience = TenantEngramAudience(kind="tenant", tenant_id="tenant-a")

    assert await store.check_engram_source_eligibility(
        audience=audience, producer_project_id="project-a"
    )
    await store.set_tenant_engram_authority(
        command=SetTenantEngramAuthorityInput(
            tenant_id="tenant-a", publisher_project_id="project-a", expected_revision=1
        ),
        actor_user_id="admin-b",
        actor_project_id="admin-project",
    )
    assert not await store.check_engram_source_eligibility(
        audience=audience, producer_project_id="project-a"
    )
