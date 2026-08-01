"""BrainCell durable-hash preflight regressions."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.parametrize(
    ("source_type", "metadata", "content_hash"),
    [
        (None, "{}", None),
        ("manual", "{}", "sha256:" + "0" * 64),
        ("synthesis", "{}", "sha256:" + "1" * 64),
    ],
)
def test_sqlite_startup_rejects_noncanonical_durable_hash_without_rewriting(
    tmp_path: Path,
    source_type: str | None,
    metadata: str,
    content_hash: str | None,
) -> None:
    db_path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(db_path) as db:
        db.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                user_id TEXT,
                cell_kind TEXT NOT NULL,
                source_type TEXT,
                source_ref TEXT,
                title TEXT,
                content TEXT NOT NULL,
                struct_data TEXT,
                keywords_text TEXT,
                scope_path TEXT,
                content_hash TEXT,
                confidence REAL NOT NULL DEFAULT 0.5,
                visibility TEXT NOT NULL DEFAULT 'tenant',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        db.execute(
            """
            INSERT INTO cells
              (id, tenant_id, cell_kind, source_type, content, struct_data, content_hash)
            VALUES ('legacy-cell', 'tenant-a', 'concept', ?, 'legacy content', ?, ?)
            """,
            (source_type, metadata, content_hash),
        )
        db.commit()

    with pytest.raises(BrainCellDataContractError):
        SqliteBrainStore(db_path=str(db_path))

    with sqlite3.connect(db_path) as db:
        assert db.execute(
            "SELECT source_type, struct_data, content_hash FROM cells"
        ).fetchone() == (source_type, metadata, content_hash)
