"""Private vector owner."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


def build_vector_ddl(vector_dim: int) -> list[str]:
    """Virtual table DDL for sqlite-vec (requires extension)."""
    return [
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS vec_cells USING vec0(
            node_id TEXT PRIMARY KEY,
            embedding float[{vector_dim}]
        )
        """,
    ]


__all__ = ("build_vector_ddl",)
