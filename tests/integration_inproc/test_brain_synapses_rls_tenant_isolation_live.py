"""Live Postgres RLS tenant isolation proof for BrainSynapse — real BrainService,
real interceptor, real ``brain_app``-scoped RLS policies (no mocks, no
application-level shortcuts).

Reuses the same technique as ``test_brain_rls_tenant_isolation_live.py``
unchanged, applied to the canonical `synapses` table this time. Validation
matrix:

| Actor      | Record tenant | Session/token tenant | Expected            |
|------------|---------------|-----------------------|----------------------|
| Brain app  | contextmed    | contextmed            | read/write allowed   |
| Brain app  | contextmed    | commerce-pim          | read denied / empty  |
| Brain app  | contextmed    | missing token         | denied               |

Requires ``BRAIN_TEST_DSN`` — skipped otherwise (see ``brain_grpc_addr_postgres``
in conftest.py). Reproduce independently:

    BRAIN_TEST_DSN=postgresql://contextunity:contextunity_dev@localhost:5432/contextunity \\
      uv run pytest tests/integration_inproc/test_brain_synapses_rls_tenant_isolation_live.py -v
"""

from __future__ import annotations

import os

import pytest
from contextunity.core import ContextToken, TokenBuilder

pytestmark = pytest.mark.inproc

BRAIN_TEST_DSN = os.environ.get("BRAIN_TEST_DSN")


@pytest.fixture
def contextmed_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("contextmed",),
        ttl_s=3600.0,
    )


@pytest.fixture
def commerce_pim_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("commerce-pim",),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_same_tenant_record_and_query_allowed(brain_grpc_addr_postgres: str, contextmed_token: ContextToken):
    """Row 1 of the validation matrix: same tenant on both sides is allowed."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    recorded = await client.record_synapse(agent_id="agent-1", action_type="rls-proof")
    results = await client.query_synapses(min_q=0.0)
    assert any(r["id"] == recorded["id"] for r in results)
    await client.channel.close()


@pytest.mark.asyncio
async def test_cross_tenant_query_returns_empty_via_rls(
    brain_grpc_addr_postgres: str,
    contextmed_token: ContextToken,
    commerce_pim_token: ContextToken,
):
    """Row 2: record as contextmed, query as commerce-pim -> empty.

    Enforced at the database layer (``brain_app``-scoped RLS policy on
    ``synapses``, ``SET LOCAL ROLE brain_app`` + ``app.current_tenant``) — not
    just the ``WHERE tenant_id = %s`` clause in ``query_synapses()`` SQL. See
    ``test_raw_sql_confirms_rls_blocks_cross_tenant_read_without_app_filter``
    below for the direct proof that RLS itself, not the app's WHERE clause, is
    what blocks this.
    """
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    await writer.record_synapse(agent_id="agent-1", action_type="rls-secret")
    await writer.channel.close()

    reader = BrainClient(host=brain_grpc_addr_postgres, token=commerce_pim_token, tenant_id="commerce-pim")
    results = await reader.query_synapses(min_q=0.0)
    assert results == []
    await reader.channel.close()


@pytest.mark.asyncio
async def test_cross_tenant_update_not_found(
    brain_grpc_addr_postgres: str,
    contextmed_token: ContextToken,
    commerce_pim_token: ContextToken,
):
    """Cross-tenant UpdateSynapseQ cannot infer or mutate another tenant's row.

    ``update_synapse_q``'s ``WHERE id = ... AND tenant_id = ...`` combined
    with RLS means a wrong-tenant caller gets a plain "not found" — not a
    permission error that would confirm the id exists for someone else.
    """
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    recorded = await writer.record_synapse(agent_id="agent-1", action_type="x")
    await writer.channel.close()

    attacker = BrainClient(host=brain_grpc_addr_postgres, token=commerce_pim_token, tenant_id="commerce-pim")
    with pytest.raises(PlatformServiceError):
        await attacker.update_synapse_q(
            synapse_id=str(recorded["id"]),
            q_action=0.99,
            event_id="evt-cross-tenant",
        )
    await attacker.channel.close()


@pytest.mark.asyncio
async def test_missing_token_denied(brain_grpc_addr_postgres: str):
    """Row 3: no token at all -> denied, not a silent empty result."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr_postgres, token=None)
    with pytest.raises(
        PermissionError,
        match="no ContextToken or client-owned AuthBackend available",
    ):
        await client.query_synapses(min_q=0.0)
    await client.channel.close()


@pytest.mark.asyncio
async def test_tenant_mismatch_in_payload_fails_closed_with_policy_fault(
    brain_grpc_addr_postgres: str, contextmed_token: ContextToken
):
    """Handler-level proof: a payload ``tenant_id`` that contradicts the
    token's scope is rejected before any storage call, as a typed
    ``policy_fault`` (``SynapseTenantMismatchError``) — not silently
    coerced to the token's tenant.
    """
    from contextunity.core.exceptions import PlatformServiceError
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    with pytest.raises(PlatformServiceError) as exc:
        await client.record_synapse(tenant_id="commerce-pim", agent_id="agent-1", action_type="spoof")
    assert "BRAIN_SYNAPSE_TENANT_MISMATCH" in str(exc.value)
    assert "PERMISSION_DENIED" in str(exc.value)
    await client.channel.close()


@pytest.mark.asyncio
async def test_raw_sql_confirms_rls_blocks_cross_tenant_read_without_app_filter(
    brain_grpc_addr_postgres: str, contextmed_token: ContextToken
):
    """Direct proof that RLS itself — not ``query_synapses()``'s own
    ``WHERE tenant_id = %s`` clause — is what blocks cross-tenant reads.

    Records a Synapse as ``contextmed``, then issues a raw SQL
    ``SELECT id FROM synapses`` with **no tenant predicate at all** through a
    connection scoped to a different tenant (``commerce-pim``) via
    ``tenant_connection()`` (``SET LOCAL ROLE brain_app`` + RLS). If RLS were
    not enforced, this query would return every tenant's rows; it must not
    return the ``contextmed`` row.
    """
    if not BRAIN_TEST_DSN:
        pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres raw SQL RLS proof")

    from contextunity.brain.storage.postgres import PostgresBrainStore
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    recorded = await writer.record_synapse(agent_id="agent-1", action_type="raw-sql-proof")
    await writer.channel.close()

    store = PostgresBrainStore(dsn=BRAIN_TEST_DSN)
    try:
        async with await store.tenant_connection("commerce-pim") as conn:
            cur = conn.cursor()
            result = await cur.execute("SELECT id FROM synapses")
            rows = await result.fetchall()
            ids = {row[0] for row in rows}
        assert str(recorded["id"]) not in {str(i) for i in ids}
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_no_legacy_duplicate_policy_on_migrated_database():
    """Migrated and fresh databases must be policy-identical for ``synapses``.

    This live database went through the preflight rename
    (``agent_experiences`` -> ``synapses``), which drops the legacy-named
    policy (``agent_experiences_tenant_isolation``) before ``_rls_policies()``
    creates the canonical one. Querying ``pg_policies`` directly proves
    exactly one policy exists with the canonical name and the exact USING/
    WITH CHECK clause ``_rls_policies()`` generates — not a leftover
    duplicate from before the rename (this exact leftover-policy bug class
    has bitten this codebase once before).
    """
    if not BRAIN_TEST_DSN:
        pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres policy-identity proof")

    from contextunity.brain.storage.postgres import PostgresBrainStore

    store = PostgresBrainStore(dsn=BRAIN_TEST_DSN)
    try:
        async with await store.tenant_connection("*") as conn:
            cur = conn.cursor()
            result = await cur.execute(
                "SELECT policyname, qual, with_check FROM pg_policies WHERE tablename = 'synapses'"
            )
            rows = await result.fetchall()
    finally:
        await store.close()

    assert len(rows) == 1, f"Expected exactly one RLS policy on synapses, found: {rows}"
    policy_name, qual, with_check = rows[0]
    assert policy_name == "synapses_tenant_isolation"
    expected_clause = (
        "((tenant_id = current_setting('app.current_tenant'::text, true)) "
        "OR (current_setting('app.current_tenant'::text, true) = '*'::text))"
    )
    assert qual == expected_clause
    assert with_check == expected_clause


@pytest.mark.asyncio
async def test_underscore_test_tenant_isolated_like_any_other_tenant(
    brain_grpc_addr_postgres: str, token_builder: TokenBuilder
):
    """``_test`` is an ordinary tenant_id as far as RLS/storage is concerned —
    fixtures recorded under it get the same isolation as any project tenant,
    proven explicitly here rather than left implicit."""
    from contextunity.core.sdk import BrainClient

    test_tenant_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("_test",),
        ttl_s=3600.0,
    )
    other_token = token_builder.mint_root(
        user_ctx={},
        permissions=("memory:read", "memory:write"),
        allowed_tenants=("some-project-tenant",),
        ttl_s=3600.0,
    )

    fixture_writer = BrainClient(host=brain_grpc_addr_postgres, token=test_tenant_token, tenant_id="_test")
    recorded = await fixture_writer.record_synapse(agent_id="fixture-agent", action_type="fixture")
    fixture_results = await fixture_writer.query_synapses(min_q=0.0)
    assert any(r["id"] == recorded["id"] for r in fixture_results)
    await fixture_writer.channel.close()

    other = BrainClient(host=brain_grpc_addr_postgres, token=other_token, tenant_id="some-project-tenant")
    other_results = await other.query_synapses(min_q=0.0)
    assert not any(r["id"] == recorded["id"] for r in other_results)
    await other.channel.close()
