"""Tests for canonical BrainCell API (M01) — storage + policy helpers.

Uses M00 shared fixtures loader where applicable.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import TypedDict

import pytest
import pytest_asyncio
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str
from contextunity.core.search_cells import CellKind, CellVisibility
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainCellDataContractError, BrainCellNotFoundError
from contextunity.brain.storage.sqlite.store import SqliteBrainStore

_FIXTURE_DIR = Path(__file__).resolve().parents[4] / "tests" / "fixtures" / "phase3"
_CELL_KINDS: dict[str, CellKind] = {
    "chunk": "chunk",
    "concept": "concept",
    "fact": "fact",
    "preference": "preference",
    "config": "config",
    "document": "document",
    "documentation": "documentation",
}


class _UpsertPayload(TypedDict):
    tenant_id: str
    user_id: str | None
    cell_kind: CellKind
    content: str
    metadata: JsonDict


def _cell_kind(value: object) -> CellKind:
    key = as_str(value)
    assert key in _CELL_KINDS
    return _CELL_KINDS[key]


@pytest_asyncio.fixture()
async def store():
    """Fresh sqlite store for cells tests."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "test_braincell.db"
        s = SqliteBrainStore(db_path=str(db_path))
        await s.ensure_schema()
        yield s


async def _upsert(
    store: SqliteBrainStore,
    *,
    tenant_id: str,
    cell_kind: CellKind,
    content: str,
    metadata: JsonDict | None = None,
    cell_id: str | None = None,
    user_id: str | None = None,
    scope_path: str | None = None,
    content_hash: str | None = None,
    source_type: str | None = None,
    source_ref: str | None = None,
    confidence: float = 0.5,
    visibility: CellVisibility = "tenant",
) -> JsonDict:
    return await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind=cell_kind,
        content=content,
        metadata=metadata,
        cell_id=cell_id,
        user_id=user_id,
        scope_path=scope_path,
        content_hash=content_hash,
        source_type=source_type,
        source_ref=source_ref,
        confidence=confidence,
        visibility=visibility,
    )


async def _query(
    store: SqliteBrainStore,
    *,
    tenant_id: str,
    query_text: str | None = None,
    cell_kind: str | None = None,
    source_type: str | None = None,
    scope_path: str | None = None,
    metadata_filter: JsonDict | None = None,
    limit: int = 10,
    offset: int = 0,
    user_id: str | None = None,
) -> list[JsonDict]:
    return await store.query_cells(
        tenant_id=tenant_id,
        query_text=query_text,
        cell_kind=cell_kind,
        source_type=source_type,
        scope_path=scope_path,
        metadata_filter=metadata_filter,
        limit=limit,
        offset=offset,
        user_id=user_id,
    )


async def _get(
    store: SqliteBrainStore,
    *,
    tenant_id: str,
    cell_id: str,
    user_id: str | None = None,
) -> JsonDict | None:
    return await store.get_cell(tenant_id=tenant_id, cell_id=cell_id, user_id=user_id)


@pytest.mark.asyncio
async def test_upsert_cell_idempotent_by_content_hash(store: SqliteBrainStore):
    """Same content produces stable id via content_hash; second upsert is no-op change."""
    payload: _UpsertPayload = {
        "tenant_id": "t1",
        "user_id": "u1",
        "cell_kind": "chunk",
        "content": "The quick brown fox.",
        "metadata": {"src": "test"},
    }
    r1 = await _upsert(store, **payload)
    r2 = await _upsert(store, **payload)
    assert r1["id"] == r2["id"]
    assert r1["content_hash"] == r2["content_hash"]


@pytest.mark.asyncio
async def test_upsert_cell_rejects_cross_authority_identity_collision(
    store: SqliteBrainStore,
) -> None:
    cell_id = "11111111-1111-4111-8111-111111111111"
    await _upsert(
        store,
        tenant_id="tenant-a",
        user_id="owner-a",
        cell_id=cell_id,
        cell_kind="chunk",
        content="original private cell",
        visibility="private",
    )

    with pytest.raises(BrainCellDataContractError):
        await _upsert(
            store,
            tenant_id="tenant-b",
            user_id="owner-b",
            cell_id=cell_id,
            cell_kind="chunk",
            content="cross-boundary overwrite",
            visibility="private",
        )

    original = await _get(
        store,
        tenant_id="tenant-a",
        user_id="owner-a",
        cell_id=cell_id,
    )
    assert original is not None
    assert original["content"] == "original private cell"
    assert (
        await _get(
            store,
            tenant_id="tenant-b",
            user_id="owner-b",
            cell_id=cell_id,
        )
        is None
    )


@pytest.mark.asyncio
async def test_query_cells_filters_user_id_kind_and_text(store: SqliteBrainStore):
    """QueryCells honors tenant + user_id + cell_kind + query_text contains + metadata."""
    await _upsert(
        store,
        tenant_id="t1",
        user_id="u1",
        cell_kind="chunk",
        content="alpha about python",
        metadata={"lang": "py"},
    )
    await _upsert(
        store,
        tenant_id="t1",
        user_id="u2",
        cell_kind="concept",
        content="beta about rust",
        metadata={"lang": "rs"},
    )
    await _upsert(
        store, tenant_id="t2", user_id="u1", cell_kind="chunk", content="gamma", metadata={}
    )

    res = await _query(
        store, tenant_id="t1", user_id="u1", cell_kind="chunk", query_text="python", limit=10
    )
    assert len(res) == 1
    assert res[0]["cell_kind"] == "chunk"
    assert "python" in as_str(res[0]["content"])
    assert "user_id" not in res[0]

    res2 = await _query(store, tenant_id="t1", metadata_filter={"lang": "rs"}, limit=5)
    assert len(res2) == 1
    assert res2[0]["cell_kind"] == "concept"


@pytest.mark.asyncio
async def test_named_user_reads_other_owner_tenant_and_public_cells(
    store: SqliteBrainStore,
) -> None:
    cells = [
        await _upsert(
            store,
            tenant_id="t1",
            user_id="owner-a",
            cell_id=f"22222222-2222-4222-8222-22222222222{index}",
            cell_kind="concept",
            content=f"{visibility} shared cell",
            visibility=visibility,
        )
        for index, visibility in enumerate(("tenant", "public"))
    ]

    visible = await _query(store, tenant_id="t1", user_id="owner-b", limit=10)
    assert {as_str(row["id"]) for row in visible} == {as_str(row["id"]) for row in cells}
    for cell in cells:
        assert (
            await _get(
                store,
                tenant_id="t1",
                user_id="owner-b",
                cell_id=as_str(cell["id"]),
            )
            is not None
        )


@pytest.mark.asyncio
async def test_private_visibility_requires_owning_user_for_query_and_get(
    store: SqliteBrainStore,
) -> None:
    private = await _upsert(
        store,
        tenant_id="t1",
        user_id="owner-a",
        cell_kind="chunk",
        content="private canonical cell",
        visibility="private",
    )

    assert await _query(store, tenant_id="t1", query_text="private canonical") == []
    assert [
        item["id"]
        for item in await _query(
            store,
            tenant_id="t1",
            user_id="owner-a",
            query_text="private canonical",
        )
    ] == [private["id"]]
    assert await _get(store, tenant_id="t1", cell_id=as_str(private["id"])) is None
    assert (
        await _get(
            store,
            tenant_id="t1",
            user_id="owner-b",
            cell_id=as_str(private["id"]),
        )
        is None
    )
    assert (
        await _get(
            store,
            tenant_id="t1",
            user_id="owner-a",
            cell_id=as_str(private["id"]),
        )
        is not None
    )


@pytest.mark.asyncio
async def test_get_cell_by_id(store: SqliteBrainStore):
    """GetCell returns the record or None."""
    r = await _upsert(store, tenant_id="tX", user_id=None, cell_kind="concept", content="only one")
    got = await _get(store, tenant_id="tX", cell_id=as_str(r["id"]))
    assert got is not None
    assert got["cell_kind"] == "concept"
    assert "user_id" not in got

    missing = await _get(store, tenant_id="tX", cell_id="nope")
    assert missing is None


@pytest.mark.asyncio
async def test_confidence_cap_applied_on_upsert(store: SqliteBrainStore):
    """auto_extract confidence is capped to the medium tier."""
    result = await _upsert(
        store,
        tenant_id="t1",
        cell_kind="fact",
        content="candidate fact",
        source_type="auto_extract",
        confidence=0.99,
    )
    got = await _get(store, tenant_id="t1", cell_id=as_str(result["id"]))
    assert got is not None
    meta = got.get("metadata")
    assert isinstance(meta, dict)
    assert meta.get("confidence") == 0.75
    assert got.get("confidence") == 0.75
    assert got.get("visibility") == "tenant"


@pytest.mark.asyncio
async def test_source_ref_persisted(store: SqliteBrainStore):
    result = await _upsert(
        store,
        tenant_id="t1",
        cell_kind="fact",
        content="with ref",
        source_type="manual",
        source_ref="conversation:abc",
    )
    got = await _get(store, tenant_id="t1", cell_id=as_str(result["id"]))
    assert got is not None
    assert got.get("source_ref") == "conversation:abc"


def test_brain_cell_not_found_error_is_contextunity_typed():
    err = BrainCellNotFoundError(tenant_id="t1", cell_id="cell-1")
    assert err.code == "BRAIN_CELL_NOT_FOUND"
    assert err.details["tenant_id"] == "t1"
    assert err.details["cell_id"] == "cell-1"


@pytest.mark.asyncio
async def test_seed_fixture_braincell_roundtrip(store: SqliteBrainStore):
    """M00 braincells_seed_43 loads and upserts deterministically."""
    braincells = as_json_dict(json.loads((_FIXTURE_DIR / "braincells_seed_43.json").read_text()))
    sample = as_json_dict_list(braincells["acme_backend"])[0]
    expected_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(
            source_type=as_str(sample.get("source_type")),
            metadata=as_json_dict(sample.get("metadata")),
        ),
        tenant_id=as_str(sample["tenant_id"]),
        user_id=as_str(sample.get("user_id")) or None,
        cell_kind=as_str(sample["cell_kind"]),
        content=as_str(sample["content"]),
    )
    assert sample["content_hash"] == expected_hash
    result = await _upsert(
        store,
        tenant_id=as_str(sample["tenant_id"]),
        user_id=as_str(sample.get("user_id")) or None,
        cell_kind=_cell_kind(sample["cell_kind"]),
        content=as_str(sample["content"]),
        metadata=as_json_dict(sample.get("metadata")),
        source_type=as_str(sample.get("source_type")) or "manual",
        scope_path=as_str(sample.get("scope_path")) or None,
        content_hash=as_str(sample.get("content_hash")) or None,
    )
    got = await _get(
        store,
        tenant_id=as_str(sample["tenant_id"]),
        cell_id=as_str(result["id"]),
    )
    assert got is not None
    assert got["content"] == sample["content"]
