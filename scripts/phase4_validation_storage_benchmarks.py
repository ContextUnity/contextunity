"""SQLite and PostgreSQL terminal-finalization benchmarks for CP-4."""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from pathlib import Path
from uuid import UUID, uuid4

from contextunity.core.narrowing import as_float, as_str
from contextunity.core.types import JsonDict, JsonValue

from scripts.phase4_validation_metrics import summarize_samples

JsonObject = JsonDict


def terminal_trace(*, trace_id: str, graph_run_id: str) -> JsonObject:
    """Build the minimal terminal trace accepted by both storage products."""
    trace: JsonObject = {
        "schema_version": "contextunity.execution-trace/v2",
        "trace_id": trace_id,
        "graph_run_id": graph_run_id,
        "tenant_id": "cp4-terminal",
        "agent_id": "router-agent",
        "session_id": "cp4-session",
        "user_id": "cp4-user",
        "project_id": "cp4-project",
        "graph_name": "cp4-graph",
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 25,
        "steps": list[JsonValue](),
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": list[JsonValue](),
        "provenance": list[JsonValue](["router:terminal"]),
        "security_flags": list[JsonValue](),
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 1,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": list[JsonValue](),
            "invalid_contribution_refs": list[JsonValue](),
            "fault_refs": list[JsonValue](),
            "effect_receipt_refs": list[JsonValue](),
            "effect_receipts": list[JsonValue](),
        },
    }
    trace["digest"] = hashlib.sha256(
        json.dumps(trace, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return trace


async def benchmark_postgres_terminal_finalization(*, dsn: str | None, warmup: int, samples: int) -> JsonObject:
    """Measure one durable PostgreSQL finalization per generated terminal trace."""
    name = "execution_trace_terminal_finalization_postgres"
    if not dsn:
        return {"name": name, "status": "required-live-dsn-unavailable", "passed": False, "target": {"p95_ms_max": 5.0}}
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from psycopg import AsyncConnection, sql

    schema = f"cp4_trace_bench_{uuid4().hex}"
    store = PostgresBrainStore(dsn=dsn, schema=schema, pool_min_size=1, pool_max_size=2)
    await store.ensure_schema()
    measurements: list[float] = []
    created = 0
    try:
        for index in range(warmup + samples):
            trace = terminal_trace(trace_id=str(uuid4()), graph_run_id=str(uuid4()))
            started = time.perf_counter()
            receipt = await store.finalize_execution_trace(terminal_trace=trace)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if receipt.get("outcome") != "created":
                raise RuntimeError("PostgreSQL terminal finalization did not create exactly one row")
            created += 1
            if index >= warmup:
                measurements.append(elapsed_ms)
    finally:
        await store.close()
        admin = await AsyncConnection.connect(dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        finally:
            await admin.close()
    results = summarize_samples(measurements, sum(measurements) / 1000.0)
    p95 = as_float(results.get("p95_ms"))
    return {
        "name": name,
        "status": "measured",
        "passed": p95 <= 5.0,
        "product_path": "PostgresBrainStore.finalize_execution_trace",
        "database_backend": "live PostgreSQL isolated schema",
        "schema_cleanup": "DROP SCHEMA CASCADE completed",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "created_rows": created,
        "writes_per_run": 1,
        "target": {"p95_ms_max": 5.0},
        "results": results,
    }


async def benchmark_terminal_finalization(*, warmup: int, samples: int, trace_rows: int) -> JsonObject:
    """Measure the indexed duplicate SQLite finalization path."""
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    if trace_rows < 1:
        raise ValueError("trace_rows must be positive")
    with tempfile.TemporaryDirectory(prefix="contextunity-cp4-traces-") as temporary:
        store = SqliteBrainStore(db_path=str(Path(temporary) / "brain.sqlite3"), vector_dim=8)
        try:
            for index in range(trace_rows):
                trace = terminal_trace(trace_id=str(UUID(int=index + 1)), graph_run_id=f"cp4-seeded-{index}")
                receipt = await store.finalize_execution_trace(terminal_trace=trace)
                if receipt.get("outcome") != "created":
                    raise RuntimeError("terminal trace seed did not create a trace")
            duplicate_trace = terminal_trace(
                trace_id="00000000-0000-4000-8000-000000000001", graph_run_id="cp4-duplicate-run"
            )
            created = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
            if created.get("outcome") != "created":
                raise RuntimeError("duplicate benchmark setup did not create a trace")
            for _ in range(warmup):
                warmup_receipt = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
                if warmup_receipt.get("outcome") != "duplicate":
                    raise RuntimeError("terminal trace warmup did not use the duplicate path")
            samples_ms: list[float] = []
            started_all = time.perf_counter()
            duplicate_outcome = ""
            for _ in range(samples):
                started = time.perf_counter()
                receipt = await store.finalize_execution_trace(terminal_trace=duplicate_trace)
                samples_ms.append((time.perf_counter() - started) * 1000.0)
                duplicate_outcome = as_str(receipt.get("outcome"))
            elapsed_s = time.perf_counter() - started_all
            with store.get_sqlite_connection() as db:
                index_names = {as_str(row[1]) for row in db.execute("PRAGMA index_list(execution_traces)")}
        finally:
            await store.close()
    if duplicate_outcome != "duplicate" or "idx_execution_traces_run" not in index_names:
        raise RuntimeError("terminal finalization did not use the indexed duplicate path")
    return {
        "name": "execution_trace_terminal_finalization_duplicate",
        "product_path": "SqliteBrainStore.finalize_execution_trace",
        "seed_rows": trace_rows,
        "duplicate_outcome": duplicate_outcome,
        "index": "idx_execution_traces_run",
        "database_backend": "temporary SQLite; PostgreSQL/RLS receipt remains required",
        "external_io": "none",
        "warmup_iterations": warmup,
        "sample_count": samples,
        "target": {"p95_ms_max": 20.0},
        "results": summarize_samples(samples_ms, elapsed_s),
    }
