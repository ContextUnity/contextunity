"""Behavior-preserving EnsureSchema storage parity cases."""

from __future__ import annotations

from pathlib import Path

from contextunity.brain.storage.sqlite import SqliteBrainStore


class EnsureSchemaMixin:
    """Schema init must be idempotent."""

    def test_double_init(self, tmp_path: Path) -> None:
        db_path = str(tmp_path / "double.sqlite3")
        s1 = SqliteBrainStore(db_path=db_path, vector_dim=8)
        s2 = SqliteBrainStore(db_path=db_path, vector_dim=8)
        # No crash = success
        assert s1.db_path == s2.db_path
