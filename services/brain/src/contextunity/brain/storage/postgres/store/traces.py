"""Agent traces storage operations."""

from __future__ import annotations

from abc import ABC

from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads.terminal_trace import validate_terminal_trace

from .base import PostgresStoreBase
from .helpers import Json, fetch_all


class TracesMixin(PostgresStoreBase, ABC):
    """Mixin for canonical v1 trace persistence and retrieval."""

    async def finalize_execution_trace(self, *, terminal_trace: JsonDict) -> JsonDict:
        """Durably create or deduplicate one strictly validated terminal trace."""
        try:
            validated = validate_terminal_trace(terminal_trace)
        except ValueError as exc:
            raise BrainValidationError("terminal trace is invalid") from exc
        canonical = dict(validated)
        supplied_digest = canonical.pop("digest", None)
        computed_digest = terminal_trace_digest(canonical)
        if supplied_digest != computed_digest:
            raise BrainValidationError("terminal trace digest mismatch")
        trace_id = str(validated["trace_id"])
        graph_run_id = str(validated["graph_run_id"])
        tenant_id = str(validated["tenant_id"])
        user_value = validated.get("user_id")
        user_id = user_value if isinstance(user_value, str) else None
        metadata: JsonDict = {
            "project_id": validated["project_id"],
            "source_scope_path": validated["source_scope_path"],
            "registration_hash": validated.get("registration_hash"),
            "plan_id": validated.get("plan_id"),
            "plan_revision": validated.get("plan_revision"),
            "parent_plan_id": validated.get("parent_plan_id"),
            "parent_plan_revision": validated.get("parent_plan_revision"),
            "replan_ref": validated.get("replan_ref"),
        }
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            inserted = await fetch_all(
                conn,
                """
                INSERT INTO execution_traces
                    (id, tenant_id, agent_id, session_id, user_id, graph_name,
                     token_usage, timing_ms, security_flags, metadata, provenance,
                     graph_run_id, payload_digest, terminal_status, terminal_reason,
                     trace_schema_version, prompt_evidence, steps, control_evidence, final_verdict)
                VALUES
                    (%(id)s, %(tenant_id)s, %(agent_id)s, %(session_id)s, %(user_id)s,
                     %(graph_name)s, %(token_usage)s, %(timing_ms)s, %(security_flags)s,
                     %(metadata)s, %(provenance)s, %(graph_run_id)s, %(payload_digest)s,
                     %(terminal_status)s, %(terminal_reason)s, %(trace_schema_version)s,
                     %(prompt_evidence)s, %(steps)s, %(control_evidence)s, %(final_verdict)s)
                ON CONFLICT (tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL
                DO NOTHING
                RETURNING id, payload_digest
                """,
                {
                    "id": trace_id,
                    "tenant_id": tenant_id,
                    "agent_id": str(validated["agent_id"]),
                    "session_id": validated.get("session_id"),
                    "user_id": user_id,
                    "graph_name": str(validated["graph_name"]),
                    "token_usage": Json(validated["usage"]),
                    "timing_ms": validated["duration_ms"],
                    "security_flags": Json({"codes": validated.get("security_flags", [])}),
                    "metadata": Json(metadata),
                    "provenance": validated.get("provenance", []),
                    "graph_run_id": graph_run_id,
                    "payload_digest": computed_digest,
                    "terminal_status": str(validated["terminal_status"]),
                    "terminal_reason": str(validated["terminal_reason"]),
                    "trace_schema_version": str(validated["schema_version"]),
                    "prompt_evidence": Json(validated.get("prompt_evidence", [])),
                    "steps": Json(validated["steps"]),
                    "control_evidence": Json(validated["control_evidence"]),
                    "final_verdict": Json(validated.get("final_verdict", {})),
                },
            )
            if inserted:
                return {
                    "trace_id": str(inserted[0].get("id", "")),
                    "graph_run_id": graph_run_id,
                    "digest": computed_digest,
                    "outcome": "created",
                }
            rows = await fetch_all(
                conn,
                """
                SELECT id, payload_digest FROM execution_traces
                WHERE tenant_id = %(tenant_id)s AND graph_run_id = %(graph_run_id)s
                """,
                {"tenant_id": tenant_id, "graph_run_id": graph_run_id},
            )
            if not rows:
                raise BrainValidationError("terminal trace finalization was not durable")
            stored_id = str(rows[0].get("id", ""))
            stored_digest = str(rows[0].get("payload_digest", ""))
            if stored_digest != computed_digest:
                raise BrainValidationError("conflicting terminal trace finalization")
            return {
                "trace_id": stored_id,
                "graph_run_id": graph_run_id,
                "digest": computed_digest,
                "outcome": "duplicate",
            }

    async def get_traces(
        self,
        *,
        tenant_id: str,
        user_id: str,
        agent_id: str | None = None,
        session_id: str | None = None,
        limit: int = 20,
        since: str | None = None,
    ) -> list[JsonDict]:
        """Get agent traces bound to one authenticated user.

        Args:
            tenant_id: Required tenant filter.
            user_id: Required user binding; omitted/blank/unbound rows fail closed.
            agent_id: Optional filter by agent.
            session_id: Optional filter by session.
            limit: Max results (default 20).
            since: ISO timestamp — only return traces after this time.

        Returns:
            List of trace dicts ordered by created_at DESC.
        """
        if not user_id.strip():
            raise BrainValidationError("execution trace user binding denied")
        conditions = [
            "tenant_id = %(tenant_id)s",
            "user_id = %(user_id)s",
            "user_id IS NOT NULL",
            "user_id != ''",
        ]
        params: dict[str, object] = {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "limit": limit,
        }

        if agent_id:
            conditions.append("agent_id = %(agent_id)s")
            params["agent_id"] = agent_id

        if session_id:
            conditions.append("session_id = %(session_id)s")
            params["session_id"] = session_id

        if since:
            conditions.append("created_at > %(since)s::timestamptz")
            params["since"] = since

        where = " AND ".join(conditions)

        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            query = [
                "SELECT id, tenant_id, agent_id, session_id, user_id, graph_name,",
                "       tool_calls, token_usage, timing_ms, security_flags,",
                "       metadata, provenance, created_at, graph_run_id, payload_digest,",
                "       terminal_status, terminal_reason, trace_schema_version,",
                "       prompt_evidence, steps, control_evidence, final_verdict",
                "FROM execution_traces",
                "WHERE " + where,
                "ORDER BY created_at DESC",
                "LIMIT %(limit)s",
            ]
            return await fetch_all(
                conn,
                "\n".join(query),
                params,
            )

    async def delete_old_execution_traces(
        self, *, tenant_id: str, older_than_days: int = 30
    ) -> int:
        """Delete only this tenant's traces older than the age threshold."""
        async with await self.tenant_connection(tenant_id, user_id="*") as conn:
            cursor = await conn.execute(
                """
                DELETE FROM execution_traces
                WHERE tenant_id = %(tenant_id)s
                  AND created_at < now() - make_interval(days => %(days)s)
                """,
                {"tenant_id": tenant_id, "days": older_than_days},
            )
            return cursor.rowcount or 0


__all__ = ["TracesMixin"]
