"""Backend contract behavior tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
)


def _seed_pre_v16_cells(
    db_path: Path,
    *,
    source_id: str | None = None,
    source_revision_id: str | None = None,
    source_record_key: str | None = None,
) -> None:
    """Create the physical v15 Cells shape without lifecycle constraints."""
    content = "legacy standalone Cell"
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual", metadata={}),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="concept",
        content=content,
    )
    with sqlite3.connect(db_path) as db:
        db.executescript(
            """
            CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO schema_meta (key, value) VALUES ('schema_version', '15');
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                user_id TEXT,
                cell_kind TEXT DEFAULT 'concept',
                source_type TEXT,
                source_id TEXT,
                source_ref TEXT,
                title TEXT,
                content TEXT NOT NULL,
                struct_data TEXT,
                keywords_text TEXT,
                scope_path TEXT,
                content_hash TEXT,
                confidence REAL NOT NULL DEFAULT 0.5,
                visibility TEXT NOT NULL DEFAULT 'tenant',
                created_at TEXT,
                updated_at TEXT
            );
            """
        )
        db.execute(
            """
            INSERT INTO cells (
                id, tenant_id, cell_kind, source_type, source_id, content, struct_data,
                content_hash, confidence, visibility
            ) VALUES (?, ?, 'concept', 'manual', ?, ?, '{}', ?, 0.5, 'tenant')
            """,
            ("legacy-cell", "tenant-a", source_id, content, content_hash),
        )
        if source_revision_id is not None or source_record_key is not None:
            db.execute("ALTER TABLE cells ADD COLUMN source_revision_id TEXT")
            db.execute("ALTER TABLE cells ADD COLUMN source_record_key TEXT")
            db.execute(
                "UPDATE cells SET source_revision_id=?, source_record_key=? WHERE id='legacy-cell'",
                (source_revision_id, source_record_key),
            )


def _seed_pre_v16_cells_with_dependents(db_path: Path) -> None:
    """Attach durable FK dependents that a Cells rebuild must preserve."""
    _seed_pre_v16_cells(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(
            """
            CREATE TABLE durable_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE
            );
            CREATE TABLE restrictive_cell_references (
                reference_id TEXT PRIMARY KEY,
                cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE RESTRICT
            );
            INSERT INTO durable_cell_references (reference_id, cell_id)
                VALUES ('cascade-reference', 'legacy-cell');
            INSERT INTO restrictive_cell_references (reference_id, cell_id)
                VALUES ('restrict-reference', 'legacy-cell');
            """
        )
