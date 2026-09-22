"""SQLite SearchCells projection-time visibility regressions."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self
from uuid import uuid4

import pytest

from contextunity.brain.storage.sqlite import SqliteBrainStore


class _SqliteTransactionExecutor(Protocol):
    def execute(self, statement: str, parameters: Sequence[object] = (), /) -> sqlite3.Cursor: ...

    def commit(self) -> None: ...


def _is_final_projection_query(statement: str) -> bool:
    return "SELECT id, cell_kind" in statement


class _ProjectionRaceConnection:
    """Explicit adapter that revokes visibility before final projection."""

    def __init__(
        self,
        connection: _SqliteTransactionExecutor,
        writer: _SqliteTransactionExecutor,
        *,
        tenant_id: str,
        cell_id: str,
    ) -> None:
        self._connection = connection
        self._writer = writer
        self._tenant_id = tenant_id
        self._cell_id = cell_id
        self.changed = False

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        return False

    def execute(self, statement: str, parameters: Sequence[object] = ()) -> sqlite3.Cursor:
        if not self.changed and _is_final_projection_query(statement):
            self.changed = True
            self._writer.execute(
                "UPDATE cells SET visibility = 'private' WHERE tenant_id = ? AND id = ?",
                (self._tenant_id, self._cell_id),
            )
            self._writer.commit()
        return self._connection.execute(statement, parameters)

    def commit(self) -> None:
        self._connection.commit()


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
    # Defensive race injection: the public search seam cannot schedule a
    # visibility revocation between selection and final projection on its own.
    # Both real connections are opened through the public API before replacing
    # only the private acquisition seam.
    with store.get_sqlite_connection() as connection, store.get_sqlite_connection() as writer:
        race_connection = _ProjectionRaceConnection(
            connection,
            writer,
            tenant_id="tenant-a",
            cell_id=cell_id,
        )

        def _race_connection(*, load_vector: bool = True) -> _ProjectionRaceConnection:
            assert load_vector is False
            return race_connection

        monkeypatch.setattr(store, "_get_connection", _race_connection)
        results = await store.hybrid_search(
            query_text="projection visibility race marker",
            query_vec=[],
            tenant_id="tenant-a",
            user_id="other-user",
        )

    assert race_connection.changed
    assert results == []
