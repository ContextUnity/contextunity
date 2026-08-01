"""Reconcile documentation ACL visibility before closing the persisted domain.

Revision ID: 0024_documentation_visibility
Revises: 0023_scope_path_retrieval
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from alembic import op
from sqlalchemy import text

revision = "0024_documentation_visibility"
down_revision = "0023_scope_path_retrieval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PREDICATE = "tenant_id = '_doc' AND visibility = 'internal'"


def _validate_receipt(receipt: Mapping[str, object]) -> None:
    """Reject malformed or false immutable first-apply evidence."""
    expected = {"matched", "updated", "residual", "out_of_scope_changed"}
    if set(receipt) != expected:
        raise RuntimeError("invalid documentation visibility migration receipt")
    counts: dict[str, int] = {}
    for key in expected:
        value = receipt[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise RuntimeError("invalid documentation visibility migration receipt")
        counts[key] = value
    if (
        counts["updated"] != counts["matched"]
        or counts["residual"] != 0
        or counts["out_of_scope_changed"] != 0
    ):
        raise RuntimeError("invalid documentation visibility migration receipt")


def _install_closed_constraint() -> None:
    op.execute(
        """DO $visibility_backfill$
        BEGIN
            ALTER TABLE cells DROP CONSTRAINT IF EXISTS cells_visibility_check;
            ALTER TABLE cells ADD CONSTRAINT cells_visibility_check
                CHECK (visibility IN ('private','tenant','public'));
        END
        $visibility_backfill$"""
    )


def upgrade() -> None:
    """Apply the bounded documentation-visibility backfill and retain immutable evidence."""
    op.execute(
        "ALTER TABLE cells ADD COLUMN IF NOT EXISTS visibility TEXT NOT NULL DEFAULT 'tenant'"
    )
    op.execute(
        """CREATE TABLE IF NOT EXISTS cell_visibility_migration_receipts (
            migration_id TEXT PRIMARY KEY,
            matched INTEGER NOT NULL,
            updated INTEGER NOT NULL,
            residual INTEGER NOT NULL,
            out_of_scope_changed INTEGER NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    bind = op.get_bind()
    existing = (
        bind.execute(
            text(
                """SELECT matched, updated, residual, out_of_scope_changed
                FROM cell_visibility_migration_receipts
                WHERE migration_id = :migration_id"""
            ),
            {"migration_id": revision},
        )
        .mappings()
        .one_or_none()
    )
    if existing is None:
        target_ids = {
            str(value)
            for value in bind.execute(text(f"SELECT id FROM cells WHERE {_PREDICATE}")).scalars()
        }
        affected_ids = {
            str(value)
            for value in bind.execute(
                text(f"UPDATE cells SET visibility = 'tenant' WHERE {_PREDICATE} RETURNING id")
            ).scalars()
        }
        residual = int(
            bind.execute(text(f"SELECT COUNT(*) FROM cells WHERE {_PREDICATE}")).scalar_one()
        )
        receipt = {
            "matched": len(target_ids),
            "updated": len(affected_ids),
            "residual": residual,
            "out_of_scope_changed": len(affected_ids - target_ids),
        }
        _validate_receipt(receipt)
        bind.execute(
            text(
                """INSERT INTO cell_visibility_migration_receipts
                (migration_id, matched, updated, residual, out_of_scope_changed)
                VALUES (:migration_id, :matched, :updated, :residual, :out_of_scope_changed)"""
            ),
            {"migration_id": revision, **receipt},
        )
    else:
        _validate_receipt(dict(existing))

    _install_closed_constraint()


def downgrade() -> None:
    """Preserve repaired rows, immutable evidence, and the closed ACL domain."""
    _install_closed_constraint()
