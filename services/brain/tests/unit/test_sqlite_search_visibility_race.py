"""SQLite SearchCells projection-time visibility regressions."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_final_projection_revalidates_visibility_after_candidate_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "visibility-race.sqlite"), vector_dim=8)
    await store.ensure_schema()
    cell_id = str(uuid4())
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id=cell_id,
        user_id="owner-a",
        cell_kind="concept",
        content="projection visibility race marker",
        source_type="manual",
        visibility="tenant",
    )
    original_get_connection = store._get_connection
    changed = False

    class RacingConnection:
        def __init__(self) -> None:
            self._connection = original_get_connection()

        def __enter__(self) -> RacingConnection:
            self._connection.__enter__()
            return self

        def __exit__(self, *args: object) -> object:
            return self._connection.__exit__(*args)

        def __getattr__(self, name: str) -> object:
            return getattr(self._connection, name)

        def execute(self, statement: str, parameters: object = ()) -> object:
            nonlocal changed
            if not changed and "SELECT id, cell_kind" in statement:
                changed = True
                with original_get_connection() as writer:
                    writer.execute(
                        "UPDATE cells SET visibility = 'private' WHERE tenant_id = ? AND id = ?",
                        ("tenant-a", cell_id),
                    )
                    writer.commit()
            return self._connection.execute(statement, parameters)

    monkeypatch.setattr(store, "_get_connection", RacingConnection)

    results = await store.hybrid_search(
        query_text="projection visibility race marker",
        query_vec=[],
        tenant_id="tenant-a",
        user_id="other-user",
    )

    assert changed
    assert results == []
