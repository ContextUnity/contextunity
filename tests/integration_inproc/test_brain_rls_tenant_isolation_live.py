"""Live Postgres RLS tenant isolation for Brain blackboard over grpc.aio."""

from __future__ import annotations

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.payload import get_dict_list, get_json_dict, get_str
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonValue

pytestmark = pytest.mark.inproc

_EMPTY_CTX: dict[str, JsonValue] = {}


@pytest.fixture
def contextmed_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("contextmed",),
        ttl_s=3600.0,
    )


@pytest.fixture
def commerce_pim_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx=_EMPTY_CTX,
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("commerce-pim",),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_same_tenant_read_allowed(brain_grpc_addr_postgres: str, contextmed_token: ContextToken) -> None:
    async with BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed") as client:
        written = await client.write_blackboard(
            tenant_id="contextmed",
            scope_path="contextmed.rls.step1",
            content={"patient": "record"},
        )
        record_id = get_str(written, "id")
        read = await client.read_blackboard(ids=[record_id], tenant_id="contextmed")
        records = get_dict_list(read, "records")
        assert len(records) == 1
        assert get_str(records[0], "id") == record_id
        assert get_json_dict(records[0], "content") == {"patient": "record"}


@pytest.mark.asyncio
async def test_live_postgres_fixture_uses_an_ephemeral_canonical_schema(
    brain_grpc_addr_postgres: str,
    brain_postgres_dsn: str,
    brain_postgres_schema: str,
) -> None:
    del brain_grpc_addr_postgres
    from psycopg import AsyncConnection

    assert brain_postgres_schema.startswith("inproc_brain_")
    connection = await AsyncConnection.connect(brain_postgres_dsn, autocommit=True)
    try:
        result = await connection.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = %s
              AND table_name IN ('conversation_records', 'episodic_events')
            ORDER BY table_name
            """,
            (brain_postgres_schema,),
        )
        rows = await result.fetchall()
    finally:
        await connection.close()

    assert rows == [("conversation_records",)]


@pytest.mark.asyncio
async def test_cross_tenant_read_returns_empty_via_rls(
    brain_grpc_addr_postgres: str,
    brain_postgres_dsn: str,
    brain_postgres_schema: str,
    contextmed_token: ContextToken,
    commerce_pim_token: ContextToken,
) -> None:
    async with BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed") as writer:
        written = await writer.write_blackboard(
            tenant_id="contextmed",
            scope_path="contextmed.rls.secret",
            content={"classified": True},
        )
        record_id = get_str(written, "id")

    async with BrainClient(host=brain_grpc_addr_postgres, token=commerce_pim_token, tenant_id="commerce-pim") as reader:
        read = await reader.read_blackboard(ids=[record_id], tenant_id="commerce-pim")
        assert get_dict_list(read, "records") == []

    store = PostgresBrainStore(dsn=brain_postgres_dsn, schema=brain_postgres_schema)
    try:
        async with await store.tenant_connection("commerce-pim") as conn:
            cur = conn.cursor()
            result = await cur.execute("SELECT id::text FROM blackboard")
            rows = await result.fetchall()
        assert rows == []
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_missing_token_denied(brain_grpc_addr_postgres: str) -> None:
    async with BrainClient(host=brain_grpc_addr_postgres, token=None) as client:
        with pytest.raises(
            PermissionError,
            match="no ContextToken or client-owned AuthBackend available",
        ):
            await client.read_blackboard(ids=["00000000-0000-0000-0000-000000000000"], tenant_id="contextmed")
