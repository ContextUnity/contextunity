"""SQLite startup preflight for canonical BrainCell content hashes."""

from __future__ import annotations

import json
import sqlite3

from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.braincell_hash_preflight import (
    validate_persisted_braincell_content_hash,
)


def validate_braincell_hashes(db: sqlite3.Connection) -> None:
    """Validate every durable Cell and install non-null write guards."""
    rows = db.execute(
        """
        SELECT tenant_id, user_id, cell_kind, source_type, content,
               struct_data, content_hash
        FROM cells
        """
    ).fetchall()
    for row in rows:
        raw_metadata = row["struct_data"]
        try:
            metadata = json.loads(raw_metadata) if isinstance(raw_metadata, str) else raw_metadata
        except json.JSONDecodeError as exc:
            raise BrainCellDataContractError(
                "Persisted BrainCell metadata is not canonical JSON"
            ) from exc
        if not is_json_dict(metadata):
            raise BrainCellDataContractError(
                "Persisted BrainCell metadata is not a canonical object"
            )
        validate_persisted_braincell_content_hash(
            tenant_id=str(row["tenant_id"]),
            user_id=None if row["user_id"] is None else str(row["user_id"]),
            cell_kind=str(row["cell_kind"]),
            source_type=None if row["source_type"] is None else str(row["source_type"]),
            content=str(row["content"]),
            metadata=JsonDict(metadata),
            content_hash=None if row["content_hash"] is None else str(row["content_hash"]),
        )
    db.execute(
        """
        CREATE TRIGGER IF NOT EXISTS cells_content_hash_insert_guard
        BEFORE INSERT ON cells
        WHEN NEW.content_hash IS NULL
        BEGIN
            SELECT RAISE(ABORT, 'BrainCell content_hash is required');
        END
        """
    )
    db.execute(
        """
        CREATE TRIGGER IF NOT EXISTS cells_content_hash_update_guard
        BEFORE UPDATE OF content_hash ON cells
        WHEN NEW.content_hash IS NULL
        BEGIN
            SELECT RAISE(ABORT, 'BrainCell content_hash is required');
        END
        """
    )


__all__ = ["validate_braincell_hashes"]
