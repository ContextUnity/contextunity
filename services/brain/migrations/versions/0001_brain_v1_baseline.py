"""Install the canonical unreleased Brain v1 schema baseline.

Revision ID: 0001_brain_v1_baseline
Revises: None
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from runpy import run_path
from typing import cast

from alembic import op

from contextunity.brain.core.config import get_env

_FROZEN_BASELINE = run_path(Path(__file__).parents[1] / "_v1_baseline_sql.py")
_BASELINE_VECTOR_DIMENSION = cast(int, _FROZEN_BASELINE["BASELINE_VECTOR_DIMENSION"])
_baseline_extension_sql = cast(
    Callable[[], Sequence[str]], _FROZEN_BASELINE["baseline_extension_sql"]
)
_baseline_schema_sql = cast(Callable[[], Sequence[str]], _FROZEN_BASELINE["baseline_schema_sql"])
_baseline_rls_sql = cast(Callable[[], Sequence[str]], _FROZEN_BASELINE["baseline_rls_sql"])
_validate_frozen_baseline = cast(Callable[[], None], _FROZEN_BASELINE["validate_frozen_baseline"])

revision = "0001_brain_v1_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Install the immutable pre-consolidation Brain v1 schema."""
    vector_dim = int(get_env("PGVECTOR_DIM") or 768)
    if vector_dim != _BASELINE_VECTOR_DIMENSION:
        raise RuntimeError(
            f"PostgreSQL v1 baseline requires PGVECTOR_DIM={_BASELINE_VECTOR_DIMENSION}"
        )
    _validate_frozen_baseline()
    for statement in _baseline_extension_sql():
        op.execute(statement)
    for statement in _baseline_schema_sql():
        op.execute(statement)
    for statement in _baseline_rls_sql():
        op.execute(statement)
