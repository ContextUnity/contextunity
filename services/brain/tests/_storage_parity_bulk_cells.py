"""Transactional bulk BrainCell persistence parity cases."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceResult,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.types import JsonDict
from services.brain.tests._storage_parity_support import TENANT

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.protocols.cells import BrainCellStorageProtocol, CellUpsertInput
from contextunity.brain.storage.sqlite import SqliteBrainStore

type AsyncRun = Callable[[Awaitable[None]], None]


class CurrentnessCellStorageProtocol(BrainCellStorageProtocol, Protocol):
    """Public storage surface needed to seed a current source-managed Cell."""

    async def apply_cell_source_command(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult: ...


def _canonical_persisted_outcome(row: JsonDict) -> JsonDict:
    """Keep only the canonical public upsert projection shared by both calls."""
    return JsonDict(
        {
            key: row[key]
            for key in (
                "id",
                "tenant_id",
                "cell_kind",
                "source_type",
                "scope_path",
                "content_hash",
                "confidence",
                "visibility",
            )
        }
    )


async def assert_singleton_bulk_matches_upsert_cell(store: BrainCellStorageProtocol) -> None:
    direct = await store.upsert_cell(
        tenant_id=TENANT,
        cell_id="singleton-bulk-parity",
        cell_kind="fact",
        content="singleton canonical persistence",
        source_type="manual",
        scope_path="parity.singleton",
        confidence=0.9,
        visibility="public",
    )
    bulk = await store.upsert_cells(
        tenant_id=TENANT,
        cells=(
            CellUpsertInput(
                cell_id="singleton-bulk-parity",
                cell_kind="fact",
                content="singleton canonical persistence",
                source_type="manual",
                scope_path="parity.singleton",
                confidence=0.9,
                visibility="public",
            ),
        ),
    )
    persisted = await store.get_cell(tenant_id=TENANT, cell_id="singleton-bulk-parity")

    assert len(bulk) == 1
    assert persisted is not None
    assert _canonical_persisted_outcome(direct) == _canonical_persisted_outcome(bulk[0])
    assert _canonical_persisted_outcome(bulk[0]) == _canonical_persisted_outcome(persisted)


async def assert_bulk_round_trip(store: BrainCellStorageProtocol) -> None:
    cells = (
        CellUpsertInput(
            cell_id="bulk-alpha",
            cell_kind="fact",
            content="bulk alpha content",
            source_type="manual",
            scope_path="parity.bulk",
        ),
        CellUpsertInput(
            cell_id="bulk-beta",
            cell_kind="concept",
            content="bulk beta content",
            source_type="test",
            scope_path="parity.bulk",
            visibility="public",
        ),
    )

    persisted = await store.upsert_cells(tenant_id=TENANT, cells=cells)

    assert [row["id"] for row in persisted] == ["bulk-alpha", "bulk-beta"]
    assert all(row["tenant_id"] == TENANT for row in persisted)
    assert all(isinstance(row["content_hash"], str) for row in persisted)
    stored_contents: list[object] = []
    for cell in cells:
        stored = await store.get_cell(tenant_id=TENANT, cell_id=cell.cell_id or "")
        assert stored is not None
        stored_contents.append(stored["content"])
    assert stored_contents == ["bulk alpha content", "bulk beta content"]


async def assert_exact_subject_query_parity(store: BrainCellStorageProtocol) -> None:
    await store.upsert_cell(
        tenant_id=TENANT,
        cell_id="subject-null-owner",
        cell_kind="fact",
        content="tenant-owned cell",
        visibility="tenant",
    )
    await store.upsert_cell(
        tenant_id=TENANT,
        cell_id="subject-owner-tenant",
        user_id="owner-a",
        cell_kind="fact",
        content="owner tenant-visible cell",
        visibility="tenant",
    )
    await store.upsert_cell(
        tenant_id=TENANT,
        cell_id="subject-owner-private",
        user_id="owner-a",
        cell_kind="fact",
        content="owner private cell",
        visibility="private",
    )
    requester_visible = await store.query_cells(tenant_id=TENANT, user_id="owner-a")
    exact_owner = await store.query_cells(
        tenant_id=TENANT,
        user_id="owner-a",
        subject=CellSourceSubject(tenant_id=TENANT, user_id="owner-a"),
        limit=1,
        offset=0,
    )
    exact_owner_page_two = await store.query_cells(
        tenant_id=TENANT,
        user_id="owner-a",
        subject=CellSourceSubject(tenant_id=TENANT, user_id="owner-a"),
        limit=1,
        offset=1,
    )
    exact_null_owner = await store.query_cells(
        tenant_id=TENANT,
        user_id="owner-a",
        subject=CellSourceSubject(tenant_id=TENANT, user_id=None),
    )

    def cell_ids(rows: list[JsonDict]) -> list[str]:
        ids: list[str] = []
        for row in rows:
            cell_id = row.get("id")
            if not isinstance(cell_id, str):
                raise AssertionError("queried cell must have a string identifier")
            ids.append(cell_id)
        return ids

    assert set(cell_ids(requester_visible)) == {
        "subject-null-owner",
        "subject-owner-tenant",
        "subject-owner-private",
    }
    assert len(exact_owner) == len(exact_owner_page_two) == 1
    assert set(cell_ids(exact_owner) + cell_ids(exact_owner_page_two)) == {
        "subject-owner-tenant",
        "subject-owner-private",
    }
    assert cell_ids(exact_null_owner) == ["subject-null-owner"]


async def assert_hash_rejection_rolls_back(store: BrainCellStorageProtocol) -> None:
    with pytest.raises(BrainCellDataContractError, match="content_hash"):
        await store.upsert_cells(
            tenant_id=TENANT,
            cells=(
                CellUpsertInput(
                    cell_id="bulk-rolled-back",
                    cell_kind="fact",
                    content="must not persist",
                    source_type="manual",
                ),
                CellUpsertInput(
                    cell_id="bulk-invalid-hash",
                    cell_kind="fact",
                    content="invalid hash rejects the batch",
                    content_hash="not-canonical",
                    source_type="manual",
                ),
            ),
        )

    assert await store.get_cell(tenant_id=TENANT, cell_id="bulk-rolled-back") is None
    assert await store.get_cell(tenant_id=TENANT, cell_id="bulk-invalid-hash") is None


async def assert_authority_conflict_rolls_back(store: BrainCellStorageProtocol) -> None:
    await store.upsert_cell(
        tenant_id=TENANT,
        cell_id="bulk-protected",
        user_id="owner-a",
        cell_kind="fact",
        content="original protected content",
        source_type="manual",
    )

    with pytest.raises(BrainCellDataContractError, match="authority boundary"):
        await store.upsert_cells(
            tenant_id=TENANT,
            cells=(
                CellUpsertInput(
                    cell_id="bulk-rolled-back-conflict",
                    cell_kind="fact",
                    content="must not persist before the conflict",
                    source_type="manual",
                ),
                CellUpsertInput(
                    cell_id="bulk-protected",
                    user_id="owner-b",
                    cell_kind="fact",
                    content="must not take over another owner",
                    source_type="manual",
                ),
            ),
        )

    assert await store.get_cell(tenant_id=TENANT, cell_id="bulk-rolled-back-conflict") is None
    protected = await store.get_cell(
        tenant_id=TENANT,
        cell_id="bulk-protected",
        user_id="owner-a",
    )
    assert protected is not None
    assert protected["content"] == "original protected content"


async def assert_tenant_conflict_rolls_back(store: BrainCellStorageProtocol) -> None:
    await store.upsert_cell(
        tenant_id="other-tenant",
        cell_id="bulk-tenant-protected",
        cell_kind="fact",
        content="other tenant protected content",
        source_type="manual",
    )

    with pytest.raises(BrainCellDataContractError, match="authority boundary"):
        await store.upsert_cells(
            tenant_id=TENANT,
            cells=(
                CellUpsertInput(
                    cell_id="bulk-rolled-back-tenant-conflict",
                    cell_kind="fact",
                    content="must not persist before the tenant conflict",
                    source_type="manual",
                ),
                CellUpsertInput(
                    cell_id="bulk-tenant-protected",
                    cell_kind="fact",
                    content="must not take over another tenant cell",
                    source_type="manual",
                ),
            ),
        )

    assert (
        await store.get_cell(tenant_id=TENANT, cell_id="bulk-rolled-back-tenant-conflict") is None
    )
    protected = await store.get_cell(tenant_id="other-tenant", cell_id="bulk-tenant-protected")
    assert protected is not None
    assert protected["content"] == "other tenant protected content"


async def assert_currentness_conflict_rolls_back(
    store: CurrentnessCellStorageProtocol,
) -> None:
    source_path = "parity.bulk.currentness"
    await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=TENANT),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key="bulk-currentness-source",
                source_uri="source://bulk-currentness-source",
                kind="knowledge",
            ),
            scope_path=source_path,
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="protected",
                    search_text="current protected source content",
                    title="currentness.txt",
                    payload={"filename": "currentness.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    current_cells = await store.query_cells(tenant_id=TENANT, scope_path=source_path)
    assert len(current_cells) == 1
    protected_id = current_cells[0]["id"]
    assert isinstance(protected_id, str)

    with pytest.raises(BrainCellDataContractError, match="authority boundary"):
        await store.upsert_cells(
            tenant_id=TENANT,
            cells=(
                CellUpsertInput(
                    cell_id="bulk-rolled-back-currentness-conflict",
                    cell_kind="fact",
                    content="must not persist before the currentness conflict",
                    source_type="manual",
                ),
                CellUpsertInput(
                    cell_id=protected_id,
                    cell_kind="fact",
                    content="must not replace a current source-managed cell",
                    source_type="manual",
                ),
            ),
        )

    assert (
        await store.get_cell(tenant_id=TENANT, cell_id="bulk-rolled-back-currentness-conflict")
        is None
    )
    protected = await store.get_cell(tenant_id=TENANT, cell_id=protected_id)
    assert protected is not None
    assert protected["content"] == "current protected source content"


class BulkCellParityMixin:
    """Bulk cell writes preserve canonical validation and transaction boundaries."""

    def test_sqlite_bulk_upsert_round_trips_canonical_cells(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_bulk_round_trip(sqlite_store))

    def test_sqlite_query_filters_exact_subject_without_changing_visibility(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_exact_subject_query_parity(sqlite_store))

    def test_sqlite_singleton_bulk_matches_upsert_cell_canonical_outcome(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_singleton_bulk_matches_upsert_cell(sqlite_store))

    def test_sqlite_bulk_upsert_hash_rejection_has_no_partial_mutation(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_hash_rejection_rolls_back(sqlite_store))

    def test_sqlite_bulk_upsert_authority_conflict_has_no_partial_mutation(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_authority_conflict_rolls_back(sqlite_store))

    def test_sqlite_bulk_upsert_tenant_conflict_has_no_partial_mutation(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_tenant_conflict_rolls_back(sqlite_store))

    def test_sqlite_bulk_upsert_currentness_conflict_has_no_partial_mutation(
        self, sqlite_store: SqliteBrainStore, run: AsyncRun
    ) -> None:
        run(assert_currentness_conflict_rolls_back(sqlite_store))
