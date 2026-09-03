"""Live PostgreSQL graph-boundary contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.test_backend_contract_graph_boundaries import (
    assert_corrupt_replay_rejects_before_comparison,
    assert_nonconcrete_tenant_rejects_graph_boundaries,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
@pytest.mark.parametrize("tenant_id", (" ", "*", "system", "project", "system:worker", "project:worker"))
async def test_postgres_nonconcrete_tenant_rejects_graph_boundaries(
    postgres_store: PostgresBrainStore,
    tenant_id: str,
) -> None:
    await assert_nonconcrete_tenant_rejects_graph_boundaries(postgres_store, tenant_id=tenant_id)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
@pytest.mark.parametrize("transactional", (False, True))
async def test_postgres_corrupt_semantic_replay_rejects_before_comparison(
    postgres_store: PostgresBrainStore,
    transactional: bool,
) -> None:
    await assert_corrupt_replay_rejects_before_comparison(
        postgres_store,
        tenant_id=f"postgres-corrupt-replay-{uuid4().hex}",
        transactional=transactional,
    )
