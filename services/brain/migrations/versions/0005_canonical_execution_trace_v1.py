"""Canonicalize terminal execution traces to v1.

Revision ID: 0005_canonical_execution_trace_v1
Revises: 0004_consolidation_dispatch_claims
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from alembic import op
from sqlalchemy import text

from contextunity.brain.storage.execution_trace_v1_migration import (
    convert_historic_execution_trace,
)

revision = "0005_canonical_execution_trace_v1"
down_revision = "0004_consolidation_dispatch_claims"
branch_labels = None
depends_on = None


def _migration_values(trace: Mapping[str, object]) -> dict[str, object]:
    metadata = {
        "project_id": trace["project_id"],
        "source_scope_path": trace["source_scope_path"],
        "registration_hash": trace.get("registration_hash"),
        "plan_id": trace.get("plan_id"),
        "plan_revision": trace.get("plan_revision"),
        "parent_plan_id": trace.get("parent_plan_id"),
        "parent_plan_revision": trace.get("parent_plan_revision"),
        "replan_ref": trace.get("replan_ref"),
    }
    return {
        "id": trace["trace_id"],
        "tenant_id": trace["tenant_id"],
        "token_usage": json.dumps(trace["usage"], separators=(",", ":")),
        "timing_ms": trace["duration_ms"],
        "security_flags": json.dumps({"codes": trace["security_flags"]}, separators=(",", ":")),
        "metadata": json.dumps(metadata, separators=(",", ":")),
        "provenance": trace["provenance"],
        "graph_run_id": trace["graph_run_id"],
        "payload_digest": trace["digest"],
        "terminal_status": trace["terminal_status"],
        "terminal_reason": trace["terminal_reason"],
        "trace_schema_version": trace["schema_version"],
        "prompt_evidence": json.dumps(trace["prompt_evidence"], separators=(",", ":")),
        "steps": json.dumps(trace["steps"], separators=(",", ":")),
        "control_evidence": json.dumps(trace["control_evidence"], separators=(",", ":")),
        "final_verdict": json.dumps(trace.get("final_verdict", {}), separators=(",", ":")),
    }


def upgrade() -> None:
    """Preflight every row, then atomically rewrite and constrain v1 fields."""
    bind = op.get_bind()
    rows = bind.execute(text("SELECT * FROM execution_traces FOR UPDATE")).mappings().all()
    converted = [_migration_values(convert_historic_execution_trace(dict(row))) for row in rows]
    update = text(
        """
        UPDATE execution_traces
        SET tool_calls = '[]'::jsonb,
            token_usage = CAST(:token_usage AS jsonb),
            timing_ms = :timing_ms,
            security_flags = CAST(:security_flags AS jsonb),
            metadata = CAST(:metadata AS jsonb),
            provenance = :provenance,
            graph_run_id = CAST(:graph_run_id AS uuid),
            payload_digest = :payload_digest,
            terminal_status = :terminal_status,
            terminal_reason = :terminal_reason,
            trace_schema_version = :trace_schema_version,
            prompt_evidence = CAST(:prompt_evidence AS jsonb),
            steps = CAST(:steps AS jsonb),
            control_evidence = CAST(:control_evidence AS jsonb),
            final_verdict = CAST(:final_verdict AS jsonb)
        WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant_id
        """
    )
    for values in converted:
        bind.execute(update, values)
    op.execute(
        "ALTER TABLE execution_traces ALTER COLUMN trace_schema_version "
        "SET DEFAULT 'contextunity.execution-trace/v1'"
    )
    op.execute(
        "ALTER TABLE execution_traces ADD CONSTRAINT execution_traces_schema_v1_check "
        "CHECK (trace_schema_version = 'contextunity.execution-trace/v1')"
    )


def downgrade() -> None:
    """Remove only the v1 schema fence; historic payloads cannot be reconstructed."""
    op.execute("ALTER TABLE execution_traces DROP CONSTRAINT execution_traces_schema_v1_check")
    op.execute("ALTER TABLE execution_traces ALTER COLUMN trace_schema_version DROP DEFAULT")
