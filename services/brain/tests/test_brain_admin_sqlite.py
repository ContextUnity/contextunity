"""Admin RPC SQLite backend — local Brain path for Forge dashboard."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict, as_str, as_str_list
from services.brain.tests._storage_parity_support import _redigest, _terminal_trace

from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.admin_ops import SqliteAdminOps


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    return SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)


@pytest.mark.asyncio
async def test_sqlite_admin_search_traces_and_analytics(
    sqlite_store: SqliteBrainStore,
) -> None:
    terminal = _terminal_trace(
        tenant_id="default",
        agent_id="agent-a",
        session_id="sess-1",
        user_id="user-1",
    )
    terminal["duration_ms"] = 120
    terminal["usage"] = {"input_tokens": 10, "output_tokens": 5, "cost_micros": 10_000}
    terminal["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "11111111-1111-4111-8111-111111111111",
            "kind": "node",
            "name": "agent-a",
            "status": "succeeded",
            "duration_ms": 120,
            "usage": {"input_tokens": 10, "output_tokens": 5, "cost_micros": 10_000},
        }
    ]
    _redigest(terminal)
    trace_id = as_str(
        (await sqlite_store.finalize_execution_trace(terminal_trace=terminal))["trace_id"]
    )
    assert trace_id

    ops = SqliteAdminOps(sqlite_store)
    tenants = ops.list_tenants()
    assert any(t["id"] == "default" for t in tenants)

    traces, total = ops.search_traces(
        tenant_id=None,
        agent_id=None,
        hours=None,
        limit=10,
        offset=0,
    )
    assert total == 1
    assert traces[0]["id"] == trace_id

    details = ops.get_trace_details(trace_id)
    assert details is not None
    assert details["agent_id"] == "agent-a"

    assert ops.get_trace_details(trace_id, tenant_id="other") is None
    assert ops.get_trace_details(trace_id, tenant_id="default") is not None

    layers = ops.get_memory_layer_stats(tenant_id=None)
    assert "conversation_records" in layers
    assert "cells" in layers

    analytics = ops.get_analytics_summary(tenant_id=None, hours=None)
    assert analytics["total_traces"] == 1
    assert analytics["total_input_tokens"] == 10
    assert as_json_dict(analytics.get("tool_usage")) == {}

    filters = ops.get_filter_options(tenant_id=None)
    assert "agent-a" in as_str_list(filters.get("agent_ids"))

    session_traces = ops.get_session_traces(session_id="sess-1", tenant_id=None)
    assert len(session_traces) == 1

    system_analytics = ops.get_system_analytics(tenant_id=None, hours=None)
    assert system_analytics["total_traces"] == 1
    assert system_analytics["avg_timing_ms"] == 120
    assert system_analytics["unique_tenants"] == 1
    assert system_analytics["unique_sessions"] == 1
    assert system_analytics["unique_users"] == 1
    assert system_analytics["total_input_tokens"] == 10
    assert system_analytics["total_output_tokens"] == 5


@pytest.mark.asyncio
async def test_admin_trace_search_applies_identity_filters_to_total_and_page(
    sqlite_store: SqliteBrainStore,
) -> None:
    """SQLite count and page use the same complete trace identity predicate."""
    for suffix, graph_name, user_id, session_id in (
        ("wanted-first", "support", "operator-1", "session-1"),
        ("wanted-second", "support", "operator-1", "session-1"),
        ("other-graph", "analytics", "operator-1", "session-1"),
        ("other-user", "support", "operator-2", "session-1"),
        ("other-session", "support", "operator-1", "session-2"),
    ):
        terminal = _terminal_trace(
            tenant_id="default",
            agent_id=f"agent-{suffix}",
            graph_name=graph_name,
            user_id=user_id,
            session_id=session_id,
        )
        await sqlite_store.finalize_execution_trace(terminal_trace=terminal)

    traces, total = SqliteAdminOps(sqlite_store).search_traces(
        tenant_id="default",
        agent_id=None,
        graph_name="support",
        user_id="operator-1",
        session_id="session-1",
        hours=None,
        limit=1,
        offset=0,
    )

    assert total == 2
    assert len(traces) == 1
    assert traces[0]["graph_name"] == "support"
    assert traces[0]["user_id"] == "operator-1"
    assert traces[0]["session_id"] == "session-1"


@pytest.mark.asyncio
async def test_memory_layer_stats_include_cell_source_types(
    sqlite_store: SqliteBrainStore,
) -> None:
    for index, source_type in enumerate(
        ("auto_extract", "documentation", "documentation", "synthesis", "manual")
    ):
        await sqlite_store.upsert_cell(
            tenant_id="demo",
            cell_kind="documentation" if source_type == "documentation" else "fact",
            content=f"{source_type} cell {index}",
            source_type=source_type,
            metadata={"fact_key": f"admin-stats-{index}"} if source_type == "synthesis" else None,
        )

    stats = SqliteAdminOps(sqlite_store).get_memory_layer_stats(tenant_id="demo")

    assert stats["cells"] == {
        "count": 5,
        "by_source_type": {
            "auto_extract": 1,
            "documentation": 2,
            "manual": 1,
            "synthesis": 1,
        },
    }
    assert stats["embedding_jobs"] == {
        "pending": 0,
        "processing": 0,
        "ready": 0,
        "failed": 0,
        "skipped": 0,
    }


@pytest.mark.asyncio
async def test_memory_layer_stats_include_embedding_job_states(
    sqlite_store: SqliteBrainStore,
) -> None:
    cell = await sqlite_store.upsert_cell(
        tenant_id="demo",
        cell_kind="documentation",
        content="queue state",
        source_type="documentation",
    )
    await sqlite_store.enqueue_embedding_job(
        tenant_id="demo",
        cell_id=str(cell["id"]),
        content_hash=str(cell["content_hash"]),
        profile="default",
        max_pending=10,
    )

    stats = SqliteAdminOps(sqlite_store).get_memory_layer_stats(tenant_id="demo")

    assert as_json_dict(stats.get("embedding_jobs")).get("pending") == 1
