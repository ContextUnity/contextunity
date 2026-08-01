"""Shared canonical Cell contract assertions for storage backends."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.contracts import BrainStorageProtocol


async def assert_cell_contract(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="auto_extract"),
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        content="A stable backend contract",
    )
    upserted = await store.upsert_cell(
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        content="A stable backend contract",
        metadata={"domain": "parity"},
        scope_path=f"{tenant_id}.memory",
        content_hash=expected_hash,
        source_type="auto_extract",
        source_ref="conversation-1",
        confidence=0.99,
        visibility="tenant",
    )
    assert set(upserted) == {
        "id",
        "tenant_id",
        "cell_kind",
        "source_type",
        "scope_path",
        "content_hash",
        "confidence",
        "visibility",
        "created_at",
        "updated_at",
    }
    assert upserted["confidence"] == 0.75
    assert upserted["content_hash"] == expected_hash

    with pytest.raises(BrainCellDataContractError, match="does not match canonical"):
        await store.upsert_cell(
            tenant_id=tenant_id,
            user_id="user-a",
            cell_kind="fact",
            content="A stable backend contract",
            content_hash="sha256:" + "0" * 64,
            source_type="auto_extract",
        )

    rows = await store.query_cells(
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        source_type="auto_extract",
        scope_path=f"{tenant_id}.memory",
        limit=10,
    )
    assert len(rows) == 1
    assert set(rows[0]) == {
        "id",
        "tenant_id",
        "cell_kind",
        "content",
        "metadata",
        "content_hash",
        "scope_path",
        "source_type",
        "source_ref",
        "confidence",
        "visibility",
    }
    assert rows[0]["id"] == upserted["id"]

    cell = await store.get_cell(
        tenant_id=tenant_id,
        cell_id=str(upserted["id"]),
        user_id="user-a",
    )
    assert cell is not None
    assert set(cell) == {
        "id",
        "tenant_id",
        "cell_kind",
        "content",
        "metadata",
        "content_hash",
        "source_type",
        "source_ref",
        "scope_path",
        "confidence",
        "visibility",
        "created_at",
        "updated_at",
    }
    assert (
        await store.get_cell(
            tenant_id=tenant_id,
            cell_id=str(upserted["id"]),
            user_id="user-b",
        )
        is not None
    )

    source_owned = await store.upsert_cell(
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        content="Source owned identity",
        source_type="auto_extract",
    )
    normalized_repeat = await store.upsert_cell(
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        content=" Source   owned\nidentity ",
        source_type="auto_extract",
    )
    other_producer = await store.upsert_cell(
        tenant_id=tenant_id,
        user_id="user-a",
        cell_kind="fact",
        content="Source owned identity",
        source_type="synthesis",
        metadata={"fact_key": "source-owned"},
    )
    assert normalized_repeat["id"] == source_owned["id"]
    assert normalized_repeat["content_hash"] == source_owned["content_hash"]
    assert other_producer["id"] != source_owned["id"]
    assert other_producer["content_hash"] != source_owned["content_hash"]

    documentation = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=f"documentation-{uuid4().hex}",
        cell_kind="documentation",
        content="Exact documentation cleanup contract",
        source_type="documentation",
        metadata={"source_path": "docs/cleanup.md"},
    )
    conflict = await store.delete_documentation_cells(
        tenant_id=tenant_id,
        targets=[(str(documentation["id"]), "stale")],
    )
    assert conflict == {
        "status": "conflict",
        "deleted_count": 0,
        "expected_count": 1,
    }
    deleted = await store.delete_documentation_cells(
        tenant_id=tenant_id,
        targets=[
            (
                str(documentation["id"]),
                str(documentation["content_hash"]),
            )
        ],
    )
    assert deleted == {
        "status": "deleted",
        "deleted_count": 1,
        "expected_count": 1,
    }
    assert (
        await store.get_cell(
            tenant_id=tenant_id,
            cell_id=str(documentation["id"]),
        )
        is None
    )


__all__ = ["assert_cell_contract"]
