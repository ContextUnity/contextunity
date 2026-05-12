"""JSON and vector serialization helpers for SQLite storage."""

from __future__ import annotations

import json
import struct
from typing import Any


def vec_to_bytes(embedding: list[float] | None) -> bytes | None:
    """Serialize float list to raw bytes for sqlite-vec."""
    if not embedding:
        return None
    return struct.pack(f"<{len(embedding)}f", *embedding)


def json_dumps(data: Any) -> str | None:
    """Serialize to JSON string, None-safe."""
    if data is None:
        return None
    return json.dumps(data, ensure_ascii=False, default=str)


def json_loads(raw: str | None) -> Any:
    """Deserialize JSON string, None-safe."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    return json.loads(raw)


def row_to_dict(row) -> dict[str, Any]:
    """Convert sqlite3.Row to dict with JSON deserialization for known fields."""
    d = dict(row)
    for key in (
        "metadata",
        "content",
        "struct_data",
        "tool_calls",
        "token_usage",
        "security_flags",
        "input_data",
        "output_data",
    ):
        if key in d and isinstance(d[key], str):
            d[key] = json_loads(d[key])
    return d


__all__ = ["vec_to_bytes", "json_dumps", "json_loads", "row_to_dict"]
