"""Agent traces storage (SQLite implementation).

Contract-compatible with ``postgres/store/traces.py``.
"""

from __future__ import annotations

import sqlite3

from contextunity.core.narrowing import as_int, as_str_list
from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_object_list

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads.terminal_trace import validate_terminal_trace

from .codecs import json_dumps, json_loads, sqlite_cell, utc_instant_text
from .connection import SqliteConnectionMixin


def _sqlite_cell(value: object) -> JsonValue:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def sqlite_row_to_json_dict(row: sqlite3.Row) -> JsonDict:
    return {key: _sqlite_cell(sqlite_cell(row, key)) for key in row.keys()}


class TracesMixin(SqliteConnectionMixin):
    """SQLite trace operations matching the PostgreSQL v1 contract."""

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
        usage = validated["usage"]
        if not is_json_dict(usage):
            raise BrainValidationError("terminal trace usage is malformed")
        with self._get_connection() as db:
            existing = db.execute(
                """
                SELECT id, payload_digest FROM execution_traces
                WHERE tenant_id = ? AND graph_run_id = ?
                """,
                (tenant_id, graph_run_id),
            ).fetchone()
            if existing is not None:
                existing_id = str(existing[0])
                existing_digest = str(existing[1])
                if existing_digest != computed_digest:
                    raise BrainValidationError("conflicting terminal trace finalization")
                return {
                    "trace_id": existing_id,
                    "graph_run_id": graph_run_id,
                    "digest": computed_digest,
                    "outcome": "duplicate",
                }
            _ = db.execute(
                """
                INSERT INTO execution_traces
                    (id, tenant_id, agent_id, session_id, user_id, graph_name,
                     token_usage, timing_ms, security_flags, metadata, provenance,
                     graph_run_id, payload_digest, terminal_status, terminal_reason,
                     trace_schema_version, prompt_evidence, steps, control_evidence, final_verdict)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trace_id,
                    tenant_id,
                    str(validated["agent_id"]),
                    validated.get("session_id"),
                    validated.get("user_id"),
                    str(validated["graph_name"]),
                    json_dumps(usage),
                    as_int(validated["duration_ms"]),
                    json_dumps({"codes": validated.get("security_flags", [])}),
                    json_dumps(metadata),
                    json_dumps(validated.get("provenance", [])),
                    graph_run_id,
                    computed_digest,
                    str(validated["terminal_status"]),
                    str(validated["terminal_reason"]),
                    str(validated["schema_version"]),
                    json_dumps(validated.get("prompt_evidence", [])),
                    json_dumps(validated["steps"]),
                    json_dumps(validated["control_evidence"]),
                    json_dumps(validated.get("final_verdict", {})),
                ),
            )
            db.commit()
        return {
            "trace_id": trace_id,
            "graph_run_id": graph_run_id,
            "digest": computed_digest,
            "outcome": "created",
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
        """Get agent traces bound to one authenticated user."""
        if not user_id.strip():
            raise BrainValidationError("execution trace user binding denied")
        conditions = [
            "tenant_id = ?",
            "user_id = ?",
            "user_id IS NOT NULL",
            "user_id != ''",
        ]
        params: list[object] = [tenant_id, user_id]

        if agent_id:
            conditions.append("agent_id = ?")
            params.append(agent_id)
        if session_id:
            conditions.append("session_id = ?")
            params.append(session_id)
        if since:
            try:
                since_text = utc_instant_text(since)
            except ValueError as exc:
                raise BrainValidationError("execution trace since timestamp is invalid") from exc
            conditions.append("cu_utc(created_at) > ?")
            params.append(since_text)

        where = " AND ".join(conditions)
        params.append(limit)

        with self._get_connection() as db:
            cursor = db.execute(
                f"""
                SELECT id, tenant_id, agent_id, session_id, user_id,
                       graph_name, tool_calls, token_usage, timing_ms,
                       security_flags, metadata, provenance, created_at,
                       graph_run_id, payload_digest, terminal_status,
                       terminal_reason, trace_schema_version, prompt_evidence, steps,
                       control_evidence, final_verdict
                FROM execution_traces
                WHERE {where}
                ORDER BY cu_utc(created_at) DESC, id DESC
                LIMIT ?
                """,
                params,
            )
            rows: list[sqlite3.Row] = list(cursor.fetchall())

        results: list[JsonDict] = []
        for row in rows:
            entry = sqlite_row_to_json_dict(row)
            for key in (
                "tool_calls",
                "token_usage",
                "security_flags",
                "metadata",
                "prompt_evidence",
                "steps",
                "control_evidence",
                "final_verdict",
            ):
                raw_val = entry.get(key)
                parsed = json_loads(raw_val if isinstance(raw_val, str) else None)
                if key in ("tool_calls", "prompt_evidence", "steps") and is_object_list(parsed):
                    tool_calls: list[JsonValue] = [item for item in parsed if is_json_dict(item)]
                    entry[key] = tool_calls
                elif key == "security_flags" and is_object_list(parsed):
                    entry[key] = [item for item in parsed if isinstance(item, str)]
                elif is_json_dict(parsed):
                    entry[key] = parsed
                else:
                    entry[key] = [] if key in ("tool_calls", "prompt_evidence", "steps") else {}
            prov = entry.get("provenance")
            if isinstance(prov, str):
                prov_parsed = json_loads(prov)
                provenance: list[JsonValue] = [s for s in as_str_list(prov_parsed)]
                entry["provenance"] = provenance
            results.append(entry)

        return results

    async def delete_old_execution_traces(
        self, *, tenant_id: str, older_than_days: int = 30
    ) -> int:
        """Delete only this tenant's traces older than the age threshold."""
        with self._get_connection() as db:
            cursor = db.execute(
                """
                DELETE FROM execution_traces
                WHERE tenant_id = ?
                  AND cu_utc(created_at) < cu_utc(datetime('now', ? || ' days'))
                """,
                (tenant_id, f"-{older_than_days}"),
            )
            db.commit()
            return cursor.rowcount or 0


__all__ = ["TracesMixin"]
