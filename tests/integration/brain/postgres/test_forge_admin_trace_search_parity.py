"""Forge-facing Brain trace search parity over real PostgreSQL."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.core.sdk.payload import get_str

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_admin_search_traces_over_postgres(
    postgres_store: PostgresBrainStore,
) -> None:
    """Live Postgres shares the complete filter predicate between count and page."""
    tenant = f"forge-admin-parity-{uuid4().hex}"
    matching_trace_id = await postgres_store.log_trace(
        tenant_id=tenant,
        agent_id="matching",
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
    )
    near_miss_ids = [
        await postgres_store.log_trace(
            tenant_id=f"other-{tenant}",
            agent_id="other-tenant",
            graph_name="rag",
            user_id="operator-1",
            session_id="session-1",
        ),
        await postgres_store.log_trace(
            tenant_id=tenant,
            agent_id="other-graph",
            graph_name="other",
            user_id="operator-1",
            session_id="session-1",
        ),
        await postgres_store.log_trace(
            tenant_id=tenant,
            agent_id="other-user",
            graph_name="rag",
            user_id="other",
            session_id="session-1",
        ),
        await postgres_store.log_trace(
            tenant_id=tenant,
            agent_id="other-session",
            graph_name="rag",
            user_id="operator-1",
            session_id="other",
        ),
        await postgres_store.log_trace(
            tenant_id=tenant,
            agent_id="other-status",
            graph_name="rag",
            user_id="operator-1",
            session_id="session-1",
        ),
        await postgres_store.log_trace(
            tenant_id=tenant,
            agent_id="other-time",
            graph_name="rag",
            user_id="operator-1",
            session_id="session-1",
        ),
    ]
    async with await postgres_store.admin_connection() as connection:
        await connection.execute(
            ("UPDATE execution_traces SET terminal_status = 'succeeded' WHERE terminal_status IS NULL"),
            {},
        )
        await connection.execute(
            "UPDATE execution_traces SET terminal_status = 'failed' WHERE id = %(id)s",
            {"id": near_miss_ids[4]},
        )
        await connection.execute(
            (
                "UPDATE execution_traces SET terminal_status = 'succeeded', "
                "created_at = now() - interval '2 hours' WHERE id = %(id)s"
            ),
            {"id": near_miss_ids[5]},
        )

    ops = create_admin_ops(postgres_store)
    traces, total = await ops.search_traces(
        tenant_id=tenant,
        agent_id=None,
        graph_name="rag",
        user_id="operator-1",
        session_id="session-1",
        status="succeeded",
        hours=1,
        limit=1,
        offset=0,
    )

    assert total == 1
    assert [get_str(trace, "id") for trace in traces] == [matching_trace_id]
