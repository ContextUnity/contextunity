"""Private blackboard owner."""

from __future__ import annotations


def _blackboard_schema(vector_dim: int) -> list[str]:
    """Blackboard scratch data table — Flat Memory Phase A.

    UNLOGGED table: no WAL overhead (2-3x faster writes). Acceptable because
    blackboard is ephemeral scratch data — loss on PostgreSQL crash is OK,
    the graph will re-execute. Trade-off: not replicated to standby.
    """
    return [
        """
        CREATE UNLOGGED TABLE IF NOT EXISTS blackboard (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id   TEXT NOT NULL,
            scope_path  LTREE NOT NULL,
            content     JSONB NOT NULL,
            embedding   VECTOR(%d) NULL,
            metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
            ttl_until   TIMESTAMPTZ NULL,
            created_by  TEXT NULL,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
        % int(vector_dim),
        """
        CREATE INDEX IF NOT EXISTS blackboard_scope_gist
            ON blackboard USING GIST (scope_path);
        """,
        "CREATE INDEX IF NOT EXISTS blackboard_tenant_idx ON blackboard (tenant_id);",
        """
        CREATE INDEX IF NOT EXISTS blackboard_ttl_idx
            ON blackboard (ttl_until) WHERE ttl_until IS NOT NULL;
        """,
    ]


__all__ = ("_blackboard_schema",)
