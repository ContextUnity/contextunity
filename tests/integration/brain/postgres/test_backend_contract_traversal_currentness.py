"""Live PostgreSQL traversal-currentness contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.test_backend_contract_traversal_currentness import (
    assert_traversal_excludes_replaced_source_managed_target,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_traversal_excludes_replaced_source_managed_target(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_traversal_excludes_replaced_source_managed_target(
        postgres_store,
        tenant_id=f"postgres-traversal-currentness-{uuid4().hex}",
    )
