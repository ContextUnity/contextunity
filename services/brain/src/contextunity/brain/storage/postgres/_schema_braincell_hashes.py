"""PostgreSQL startup preflight for canonical BrainCell content hashes."""

from __future__ import annotations

from contextunity.core.types import JsonDict, is_json_dict
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.braincell_hash_preflight import (
    validate_persisted_braincell_content_hash,
)


def _required_str(row: JsonDict, key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str):
        raise BrainCellDataContractError(f"Persisted BrainCell {key} is invalid")
    return value


async def validate_braincell_hashes(conn: AsyncConnection[object]) -> None:
    """Validate every durable Cell before the service accepts traffic."""
    cursor = conn.cursor(row_factory=dict_row)
    result = await cursor.execute(
        """
        SELECT tenant_id, user_id, cell_kind, source_type, content,
               struct_data, content_hash
        FROM cells
        """.encode()
    )
    rows: list[dict[str, object]] = await result.fetchall()
    for raw_row in rows:
        if not is_json_dict(raw_row):
            raise BrainCellDataContractError("Persisted BrainCell row is invalid")
        row = JsonDict(raw_row)
        user_id = row.get("user_id")
        source_type = row.get("source_type")
        metadata = row.get("struct_data")
        content_hash = row.get("content_hash")
        if user_id is not None and not isinstance(user_id, str):
            raise BrainCellDataContractError("Persisted BrainCell user_id is invalid")
        if source_type is not None and not isinstance(source_type, str):
            raise BrainCellDataContractError("Persisted BrainCell source_type is invalid")
        if not is_json_dict(metadata):
            raise BrainCellDataContractError(
                "Persisted BrainCell metadata is not a canonical object"
            )
        if content_hash is not None and not isinstance(content_hash, str):
            raise BrainCellDataContractError("Persisted BrainCell content_hash is invalid")
        validate_persisted_braincell_content_hash(
            tenant_id=_required_str(row, "tenant_id"),
            user_id=user_id,
            cell_kind=_required_str(row, "cell_kind"),
            source_type=source_type,
            content=_required_str(row, "content"),
            metadata=JsonDict(metadata),
            content_hash=content_hash,
        )


__all__ = ["validate_braincell_hashes"]
