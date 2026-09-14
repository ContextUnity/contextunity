"""Live RLS context admission checks for the canonical Brain migration chain."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError

from tests.integration.brain.postgres.support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tenant_id", "user_id"),
    (
        (" ", None),
        ("*", None),
        ("*", "ordinary-user"),
        ("system", None),
        ("project", None),
        ("system:worker", None),
        ("project:worker", None),
    ),
)
async def test_postgres_rejects_nonconcrete_application_rls_context(
    brain_test_dsn: str, tenant_id: str, user_id: str | None
) -> None:
    schema = f"rls_context_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        with pytest.raises(BrainValidationError, match="concrete tenant_id"):
            async with await store.tenant_connection(tenant_id, user_id=user_id):
                pass


@pytest.mark.asyncio
async def test_postgres_admin_connection_is_the_only_wildcard_rls_path(brain_test_dsn: str) -> None:
    schema = f"rls_context_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        async with await store.admin_connection() as conn:
            result = await conn.execute("SELECT current_setting('app.current_tenant', true)")
            assert await result.fetchone() == ("*",)
