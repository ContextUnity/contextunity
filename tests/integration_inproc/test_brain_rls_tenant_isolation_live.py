"""Live Postgres RLS tenant isolation proof — real BrainService, real interceptor,
real ``brain_app``-scoped RLS policies (no mocks, no application-level shortcuts).

Milestone 06 (CP-1a): "RLS exists in SQL generation, but Phase 1 must prove
isolation rather than assume it." ``tests/integration_inproc/test_brain_blackboard_
inproc_grpc.py`` already proves cross-tenant isolation over SQLite, but SQLite
enforces it purely via an application-level ``WHERE tenant_id = ?`` filter — it
never exercises ``SET LOCAL ROLE brain_app`` or an actual RLS policy. This file
is the Postgres-backed equivalent, matching the validation matrix in
``planner/roadmap/phase-01/phase-01.md`` §1.7:

| Actor      | Record tenant | Session/token tenant | Expected            |
|------------|---------------|-----------------------|----------------------|
| Brain app  | contextmed    | contextmed            | read/write allowed   |
| Brain app  | contextmed    | commerce-pim          | read denied / empty  |
| Brain app  | contextmed    | missing token         | denied               |

Requires ``BRAIN_TEST_DSN`` — skipped otherwise (see ``brain_grpc_addr_postgres``
in conftest.py). The host shell cannot reach the Docker bridge network directly,
so run this against the live ``cu-postgres`` container from inside a container
joined to its network, e.g.:

    docker run --rm --network contextunity_default \\
      -v "$REPO:$REPO" -v "$HOME/.local/share/uv:$HOME/.local/share/uv" \\
      -e BRAIN_TEST_DSN="postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity" \\
      -w "$REPO" python:3.13-slim "$REPO/.venv/bin/python3" -m pytest \\
      tests/integration_inproc/test_brain_rls_tenant_isolation_live.py -v
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, TokenBuilder

pytestmark = pytest.mark.inproc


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
async def test_same_tenant_read_allowed(brain_grpc_addr_postgres: str, contextmed_token: ContextToken):
    """Row 1 of the validation matrix: same tenant on both sides is allowed."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    written = await client.write_blackboard(
        tenant_id="contextmed",
        scope_path="contextmed.rls.step1",
        content={"patient": "record"},
    )
    read = await client.read_blackboard(ids=[str(written["id"])], tenant_id="contextmed")
    records = read.get("records")
    assert isinstance(records, list)
    assert len(records) == 1
    assert records[0]["id"] == written["id"]
    assert records[0]["content"] == {"patient": "record"}
    await client.channel.close()


@pytest.mark.asyncio
async def test_cross_tenant_read_returns_empty_via_rls(
    brain_grpc_addr_postgres: str,
    contextmed_token: ContextToken,
    commerce_pim_token: ContextToken,
):
    """Row 2: write as contextmed, read the same UUID as commerce-pim -> empty.

    This is enforced at the database layer (``brain_app``-scoped RLS policy on
    ``blackboard``, ``SET LOCAL ROLE brain_app`` + ``app.current_tenant``) —
    not just the ``WHERE tenant_id = %s`` clause in ``read_blackboard()`` SQL,
    since the whole point of this milestone is proving RLS itself, not just
    application code, blocks the cross-tenant read.
    """
    from contextunity.core.sdk import BrainClient

    writer = BrainClient(host=brain_grpc_addr_postgres, token=contextmed_token, tenant_id="contextmed")
    written = await writer.write_blackboard(
        tenant_id="contextmed",
        scope_path="contextmed.rls.secret",
        content={"classified": True},
    )
    await writer.channel.close()

    reader = BrainClient(host=brain_grpc_addr_postgres, token=commerce_pim_token, tenant_id="commerce-pim")
    read = await reader.read_blackboard(ids=[str(written["id"])], tenant_id="commerce-pim")
    assert read.get("records") == []
    await reader.channel.close()


@pytest.mark.asyncio
async def test_missing_token_denied(brain_grpc_addr_postgres: str):
    """Row 3: no token at all -> denied, not a silent empty result.

    ``BrainClient`` fails closed before ever reaching the wire: with no
    ``ContextToken`` and no token factory it cannot build gRPC metadata at
    all, so the request never gets a chance to run without a token.
    """
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=brain_grpc_addr_postgres, token=None)
    with pytest.raises(PermissionError, match="no ContextToken available"):
        await client.read_blackboard(ids=["00000000-0000-0000-0000-000000000000"], tenant_id="contextmed")
    await client.channel.close()
