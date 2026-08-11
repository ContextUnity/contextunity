"""`BrainAdminClient.admin_search_traces` over canonical storage — SQLite and
Postgres parity, regression-testing that it works over canonical storage in
both modes.

The dashboard's `/traces/` route (`dashboard/pages/builders.py::
traces_search_context`) calls exactly this method. Before this test,
`services/forge/tests/support/sqlite_admin_client.py`'s
``SqliteAdminStorageClient`` — a full `BrainAdminClient`-shaped adapter
purpose-built for this — existed but was never imported anywhere (confirmed
by grep). Despite its name, it dispatches on the storage instance's type via
`create_admin_ops()`, so it works unchanged against a live Postgres store.
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncGenerator
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore

# services/forge/tests/support/ isn't part of the installed contextunity.forge
# package (no __init__.py chain reaches it) — add the tests/ dir to sys.path
# so the existing test-support module can be imported like any other helper.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support.sqlite_admin_client import SqliteAdminStorageClient  # noqa: E402

BRAIN_TEST_DSN = os.environ.get("BRAIN_TEST_DSN")
TENANT = "forge-admin-parity"


@pytest.mark.asyncio
async def test_admin_search_traces_over_sqlite(tmp_path):
    storage = SqliteBrainStore(db_path=str(tmp_path / "admin-parity.sqlite3"), vector_dim=8)
    await storage.log_trace(tenant_id=TENANT, agent_id="agent-x", graph_name="rag")

    client = SqliteAdminStorageClient(storage)
    result = await client.admin_search_traces(tenant_id=TENANT, limit=10)

    traces = result["traces"]
    assert isinstance(traces, list)
    assert len(traces) == 1
    assert traces[0]["agent_id"] == "agent-x"


@pytest_asyncio.fixture
async def postgres_storage() -> AsyncGenerator[PostgresBrainStore, None]:
    dsn = BRAIN_TEST_DSN
    if dsn is None:
        pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres parity test")
    from psycopg import AsyncConnection, sql

    schema = f"forge_admin_parity_{uuid4().hex}"
    store = PostgresBrainStore(dsn=dsn, schema=schema)
    await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    try:
        yield store
    finally:
        await store.close()
        admin = await AsyncConnection.connect(dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_admin_search_traces_over_postgres(postgres_storage: PostgresBrainStore) -> None:
    tenant = f"{TENANT}-{uuid4().hex}"
    await postgres_storage.log_trace(tenant_id=tenant, agent_id="agent-x", graph_name="rag")

    client = SqliteAdminStorageClient(postgres_storage)
    result = await client.admin_search_traces(tenant_id=tenant, limit=10)

    traces = result["traces"]
    assert isinstance(traces, list)
    assert len(traces) == 1
    assert traces[0]["agent_id"] == "agent-x"
