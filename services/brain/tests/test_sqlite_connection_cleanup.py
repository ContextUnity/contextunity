"""SQLite connection cleanup contracts."""

from __future__ import annotations

import sqlite3

import pytest

from contextunity.brain.storage.sqlite.store import SqliteBrainStore


class ClosingFailureConnection(sqlite3.Connection):
    """Connection that proves cleanup is chained to a primary failure."""

    def close(self) -> None:
        raise RuntimeError("close failed")


class ClosingFailureStore(SqliteBrainStore):
    """Public tenant connection seam backed by a deterministic close failure."""

    def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection:
        _ = load_vector
        return sqlite3.connect(":memory:", factory=ClosingFailureConnection)


@pytest.mark.asyncio
async def test_tenant_connection_preserves_primary_failure_when_close_fails() -> None:
    store = ClosingFailureStore(db_path=":memory:")

    with pytest.raises(ValueError, match="primary failure") as error:
        async with await store.tenant_connection("tenant-a"):
            raise ValueError("primary failure")

    assert isinstance(error.value.__cause__, RuntimeError)
