"""Shared parity tests for Brain storage backends.

Runs against SQLite by default. Live PostgreSQL parity is owned by
``tests/integration/brain/postgres/test_storage_parity.py``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Iterator
from hashlib import sha256
from json import dumps as canonical_dumps
from pathlib import Path
from shutil import copyfile
from typing import Protocol
from uuid import uuid4

import pytest
from contextunity.core.types import JsonDict

from contextunity.brain.storage.sqlite import SqliteBrainStore

__all__ = [
    "AsyncRunner",
    "OTHER_TENANT",
    "TENANT",
    "USER",
    "_redigest",
    "_terminal_trace",
    "_v7_graph_first_terminal_trace",
    "run",
    "sqlite_store",
]


class AsyncRunner(Protocol):
    """Synchronously execute a typed coroutine for SQLite parity tests."""

    def __call__[Result](self, coroutine: Coroutine[object, object, Result]) -> Result: ...


# ── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def sqlite_schema_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the canonical empty SQLite schema once for parity cases."""
    template_path = tmp_path_factory.mktemp("sqlite-schema") / "template.sqlite3"
    _ = SqliteBrainStore(db_path=str(template_path), vector_dim=8)
    return template_path


@pytest.fixture
def sqlite_store(tmp_path: Path, sqlite_schema_template: Path) -> SqliteBrainStore:
    """Copy an isolated canonical SQLite schema for each parity case."""
    db_path = tmp_path / "test_brain.sqlite3"
    copyfile(sqlite_schema_template, db_path)
    return SqliteBrainStore(db_path=str(db_path), vector_dim=8)


@pytest.fixture
def run() -> Iterator[AsyncRunner]:
    """Run each test's async storage calls on one isolated event loop."""
    with asyncio.Runner() as runner:

        def _run[Result](coroutine: Coroutine[object, object, Result]) -> Result:
            return runner.run(coroutine)

        yield _run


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


def _v7_graph_first_terminal_trace(
    *, tenant_id: str = TENANT, graph_run_id: str | None = None
) -> JsonDict:
    """Build one terminal v7 trace with the closed graph-first read evidence."""
    trace = _terminal_trace(tenant_id=tenant_id, graph_run_id=graph_run_id)
    trace["schema_version"] = "contextunity.execution-trace/v7"
    control = trace["control_evidence"]
    assert isinstance(control, dict)
    control["brain_reads"] = [
        {
            "query_kind": "graph_first",
            "requested_depth": "standard",
            "effective_depth": "standard",
            "outcome": "no_evidence",
            "degraded": False,
            "queue_wait_ms": 0,
            "duration_ms": 0,
            "retryable": False,
            "fault_ref": None,
            "retrieval_explanation": {
                "outcome": "no_evidence",
                "source": "graph",
                "fallback": "none",
                "matched_ref_count": 0,
            },
        }
    ]
    _redigest(trace)
    return trace


def _redigest(trace: JsonDict) -> None:
    canonical = dict(trace)
    canonical.pop("digest", None)
    trace["digest"] = sha256(
        canonical_dumps(
            canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
