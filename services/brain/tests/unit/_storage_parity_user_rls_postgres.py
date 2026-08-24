"""Behavior-preserving UserWildcardRlsPostgres storage parity cases."""

from __future__ import annotations

import pytest

from ._storage_parity_support import BRAIN_TEST_DSN


@pytest.mark.skipif(
    not BRAIN_TEST_DSN, reason="BRAIN_TEST_DSN not set — skipping Postgres RLS test"
)
class UserWildcardRlsPostgresMixin:
    """Live proof for the ``app.current_user = '*'`` wildcard in user-level
    RLS policies ('*' must be an admin/maintenance affordance, not blanket
    visibility). ``test_rls_policies.py`` only asserts the SQL
    text contains the wildcard — this proves the actual Postgres behavior:
    a normal user session cannot read another user's private ``cells`` rows, while
    the per-tenant user wildcard session sees both. Cross-tenant admin access
    uses the separately named ``admin_connection()`` capability.
    """

    @pytest.mark.asyncio
    async def test_user_isolation_enforced_and_wildcard_bypasses_it(self, postgres_store):
        import uuid as _uuid

        tenant = f"rls-user-{_uuid.uuid4().hex}"
        await postgres_store.upsert_cell(
            tenant_id=tenant,
            cell_id=f"{tenant}-a",
            user_id="user-a",
            cell_kind="concept",
            content="user a cell",
            source_type="manual",
            visibility="private",
        )
        await postgres_store.upsert_cell(
            tenant_id=tenant,
            cell_id=f"{tenant}-b",
            user_id="user-b",
            cell_kind="concept",
            content="user b cell",
            source_type="manual",
            visibility="private",
        )

        async def _visible_ids(user_id: str) -> set[str]:
            async with await postgres_store.tenant_connection(tenant, user_id=user_id) as conn:
                cursor = await conn.execute("SELECT id FROM cells WHERE tenant_id = %s", (tenant,))
                rows = await cursor.fetchall()
            return {row[0] for row in rows}

        assert await _visible_ids("user-a") == {f"{tenant}-a"}
        assert await _visible_ids("user-b") == {f"{tenant}-b"}
        # Admin/maintenance wildcard path — sees every user's rows.
        assert await _visible_ids("*") == {f"{tenant}-a", f"{tenant}-b"}
