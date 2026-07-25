"""Repair legacy documentation rows to the canonical persisted pair.

Revision ID: 0025_documentation_cell_kind
Revises: 0024_documentation_visibility
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from alembic import op
from sqlalchemy import text

revision = "0025_documentation_cell_kind"
down_revision = "0024_documentation_visibility"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The old `_doc` writer accepted generic source labels (for example `manual`)
# while persisting the generic `document` kind. Every such `_doc` document is
# repaired to the one canonical documentation pair; unrelated cell kinds and
# tenants remain outside this predicate.
_PREDICATE = (
    "tenant_id = '_doc' AND (cell_kind = 'document' OR cell_kind = 'documentation') "
    "AND (cell_kind = 'document' OR source_type <> 'documentation' "
    "OR source_type IS NULL OR visibility <> 'tenant' OR visibility IS NULL)"
)
_RECEIPT_TABLE = "documentation_cell_kind_migration_receipts"


def _validate_receipt(receipt: Mapping[str, object]) -> None:
    """Reject malformed or false immutable first-apply evidence."""
    expected = {"matched", "updated", "residual", "out_of_scope_changed"}
    if set(receipt) != expected:
        raise RuntimeError("invalid documentation cell kind migration receipt")
    counts: dict[str, int] = {}
    for key in expected:
        value = receipt[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise RuntimeError("invalid documentation cell kind migration receipt")
        counts[key] = value
    if (
        counts["updated"] != counts["matched"]
        or counts["residual"] != 0
        or counts["out_of_scope_changed"] != 0
    ):
        raise RuntimeError("invalid documentation cell kind migration receipt")


def upgrade() -> None:
    """Repair legacy `_doc` document records to the exact persisted pair."""
    bind = op.get_bind()
    bind.execute(
        text(
            f"""CREATE TABLE IF NOT EXISTS {_RECEIPT_TABLE} (
                migration_id TEXT PRIMARY KEY,
                matched INTEGER NOT NULL,
                updated INTEGER NOT NULL,
                residual INTEGER NOT NULL,
                out_of_scope_changed INTEGER NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
    )
    existing = (
        bind.execute(
            text(
                f"""SELECT matched, updated, residual, out_of_scope_changed
                FROM {_RECEIPT_TABLE}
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
                text(
                    f"UPDATE cells SET cell_kind = 'documentation', source_type = 'documentation', visibility = 'tenant' "
                    f"WHERE {_PREDICATE} RETURNING id"
                )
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
                f"""INSERT INTO {_RECEIPT_TABLE}
                (migration_id, matched, updated, residual, out_of_scope_changed)
                VALUES (:migration_id, :matched, :updated, :residual, :out_of_scope_changed)"""
            ),
            {"migration_id": revision, **receipt},
        )
    else:
        _validate_receipt(dict(existing))


def downgrade() -> None:
    """Preserve repaired rows and immutable evidence on downgrade."""
    return None
