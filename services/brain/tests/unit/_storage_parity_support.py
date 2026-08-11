"""Shared parity tests for Brain storage backends.

Runs against SQLite by default. Postgres parity gated by
``BRAIN_TEST_DSN`` env var — skipped entirely when unset.

Run: ``uv run pytest services/brain/tests/unit/test_storage_parity.py -v``
Run against Postgres too: ``BRAIN_TEST_DSN=postgresql://... uv run pytest ...``
"""

from __future__ import annotations

import asyncio
import os
from hashlib import sha256
from json import dumps as canonical_dumps
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from contextunity.core.types import JsonDict

from contextunity.brain.storage.sqlite import SqliteBrainStore

# ── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    """Fresh SQLite backend per test — isolated DB file."""
    return SqliteBrainStore(
        db_path=str(tmp_path / "test_brain.sqlite3"),
        vector_dim=8,  # small dim for fast tests
    )


@pytest.fixture
def run(sqlite_store):
    """Helper to run async methods synchronously."""

    def _run(coro):
        return asyncio.run(coro)

    return _run


BRAIN_TEST_DSN = os.environ.get("BRAIN_TEST_DSN")
TENANT = "test-tenant"
OTHER_TENANT = "other-tenant"
USER = "user-123"


def _terminal_trace(*, tenant_id: str = TENANT, graph_run_id: str | None = None) -> JsonDict:
    trace: JsonDict = {
        "schema_version": "contextunity.execution-trace/v2",
        "trace_id": str(uuid4()),
        "graph_run_id": graph_run_id or str(uuid4()),
        "tenant_id": tenant_id,
        "agent_id": "router-agent",
        "session_id": "session-a",
        "user_id": "user-a",
        "project_id": "project-a",
        "graph_name": "graph-a",
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 25,
        "steps": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["router:terminal"],
        "security_flags": [],
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 1,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": [],
            "effect_receipt_refs": ["44444444-4444-4444-8444-444444444444"],
            "effect_receipts": [
                {
                    "receipt_id": "44444444-4444-4444-8444-444444444444",
                    "operation_id": "55555555-5555-4555-8555-555555555555",
                    "idempotency_key": "66666666-6666-4666-8666-666666666666",
                    "effect_state": "committed",
                    "replay_safe": False,
                    "adapter_id": "federated:write",
                    "capability_id": "federated:write",
                    "effect_or_result_hash": "b" * 64,
                }
            ],
        },
    }
    trace["digest"] = sha256(
        canonical_dumps(trace, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return trace


def _redigest(trace: JsonDict) -> None:
    canonical = dict(trace)
    canonical.pop("digest", None)
    trace["digest"] = sha256(
        canonical_dumps(
            canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


@pytest_asyncio.fixture
async def postgres_store():
    """Live Postgres backend — skipped unless BRAIN_TEST_DSN is set.

    Must be an async fixture (not a sync one wrapping asyncio.run()): the
    underlying AsyncConnectionPool binds its background worker tasks to
    whatever event loop is running when the pool opens. A sync fixture
    handed to a test that calls asyncio.run() once per operation would
    create a new event loop on every call, orphaning the pool's workers
    from the very first call onward and hanging forever on the second.
    """
    if not BRAIN_TEST_DSN:
        pytest.skip("BRAIN_TEST_DSN not set — skipping Postgres parity test")
    from psycopg import AsyncConnection, sql

    from contextunity.brain.storage.postgres import PostgresBrainStore

    schema = f"trace_parity_{uuid4().hex}"
    store = PostgresBrainStore(dsn=BRAIN_TEST_DSN, schema=schema)
    await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    try:
        yield store
    finally:
        await store.close()
        admin = await AsyncConnection.connect(BRAIN_TEST_DSN, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()
