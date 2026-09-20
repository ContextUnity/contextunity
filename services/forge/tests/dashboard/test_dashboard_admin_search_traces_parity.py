"""Canonical AdminQueryProtocol trace-search parity for Forge dashboard consumers."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.protocols.admin import AdminQueryProtocol
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.sdk.payload import get_str
from support.trace_fixtures import canonical_terminal_trace

TENANT = "forge-admin-parity"


async def search_trace_agent_ids(
    ops: AdminQueryProtocol, *, tenant_id: str
) -> tuple[list[str], int]:
    """Read the public admin storage contract used by Forge dashboard tests."""
    traces, total = await ops.search_traces(
        tenant_id=tenant_id,
        agent_id=None,
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
        hours=None,
        limit=10,
        offset=0,
    )
    return [get_str(trace, "agent_id") for trace in traces], total


@pytest.mark.asyncio
async def test_admin_search_traces_over_sqlite(tmp_path: Path) -> None:
    storage = SqliteBrainStore(db_path=str(tmp_path / "admin-parity.sqlite3"), vector_dim=8)
    terminal = canonical_terminal_trace(
        tenant_id=TENANT,
        agent_id="agent-x",
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
    )
    await storage.finalize_execution_trace(terminal_trace=terminal)

    ops: AdminQueryProtocol = create_admin_ops(storage)
    agent_ids, total = await search_trace_agent_ids(ops, tenant_id=TENANT)

    assert total == 1
    assert agent_ids == ["agent-x"]
