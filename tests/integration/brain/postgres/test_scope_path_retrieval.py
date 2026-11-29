"""Real storage parity for canonical exact-or-descendant scope retrieval."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import CellSearchResult, PostgresBrainStore, ScopePath
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)


async def _seed(store: PostgresBrainStore) -> None:
    rows = (
        ("root", "system.blueprints"),
        ("child", "system.blueprints.router"),
        ("grandchild", "system.blueprints.router.tools"),
        ("sibling", "system.other"),
    )
    for cell_id, scope_path in rows:
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            cell_kind="chunk",
            content=f"scope retrieval marker {cell_id}",
            source_type="manual",
            scope_path=scope_path,
            visibility="tenant",
        )
    await store.upsert_cell(
        tenant_id="tenant-b",
        cell_id="other-tenant",
        cell_kind="chunk",
        content="scope retrieval marker",
        source_type="manual",
        scope_path="system.blueprints",
        visibility="tenant",
    )


async def _replace_source_record(store: PostgresBrainStore) -> None:
    subject = CellSourceSubject(tenant_id="tenant-a")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = CellSourceRef(
        source_key="scope-currentness",
        source_uri="source://scope-currentness",
        kind="knowledge",
    )
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="system.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=tuple(
                CellSourceRecord(
                    record_key=f"stale-{index:03d}",
                    search_text=f"scope currentness marker stale {index}",
                    title="scope currentness marker",
                    payload={"filename": "scope currentness marker"},
                )
                for index in range(101)
            ),
        ),
        producer_source_type="manual",
    )
    await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="system.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text="scope currentness marker current",
                    title="scope.txt",
                    payload={"filename": "scope.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )


async def _current_scope_search(
    store: PostgresBrainStore,
    *,
    user_id: str | None = None,
) -> list[CellSearchResult]:
    return await store.hybrid_search(
        query_text="scope currentness marker",
        query_vec=[0.0] * 8,
        tenant_id="tenant-a",
        scope=ScopePath(path="system.currentness"),
        scope_match="exact",
        max_depth=0,
        candidate_k=100,
        limit=100,
        current_only=True,
        user_id=user_id,
    )


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_scope_path_retrieval_through_public_storage_backends(
    postgres_store: PostgresBrainStore,
) -> None:
    await _seed(postgres_store)

    exact = await postgres_store.hybrid_search(
        query_text="scope retrieval marker",
        query_vec=[0.0] * 8,
        tenant_id="tenant-a",
        scope=ScopePath(path="system.blueprints"),
        scope_match="exact",
        max_depth=0,
        limit=10,
    )
    descendants = await postgres_store.hybrid_search(
        query_text="scope retrieval marker",
        query_vec=[0.0] * 8,
        tenant_id="tenant-a",
        scope=ScopePath(path="system.blueprints"),
        scope_match="descendants",
        max_depth=1,
        limit=10,
    )

    assert {item.node.id for item in exact} == {"root"}
    assert {item.node.id for item in descendants} == {"root", "child"}
    assert all(item.node.tenant_id == "tenant-a" for item in descendants)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_scope_search_excludes_private_competing_and_noncurrent_rows_without_mutation(
    postgres_store: PostgresBrainStore,
) -> None:
    await _replace_source_record(postgres_store)
    await postgres_store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="tenant-visible",
        cell_kind="chunk",
        content="scope currentness marker visible",
        source_type="manual",
        scope_path="system.currentness",
        visibility="tenant",
    )
    await postgres_store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="tenant-private",
        cell_kind="chunk",
        content="scope currentness marker private",
        source_type="manual",
        scope_path="system.currentness",
        visibility="private",
        user_id="owner-a",
    )
    await postgres_store.upsert_cell(
        tenant_id="tenant-b",
        cell_id="other-tenant",
        cell_kind="chunk",
        content="scope currentness marker other tenant",
        source_type="manual",
        scope_path="system.currentness",
        visibility="tenant",
    )

    before = await _current_scope_search(postgres_store)
    owner = await _current_scope_search(postgres_store, user_id="owner-a")
    after = await _current_scope_search(postgres_store)

    public_contents = {result.node.content for result in before}
    owner_contents = {result.node.content for result in owner}
    assert public_contents == {
        "scope currentness marker current",
        "scope currentness marker visible",
    }
    assert owner_contents == public_contents | {"scope currentness marker private"}
    assert before == after
