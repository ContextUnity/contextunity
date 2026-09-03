"""Live PostgreSQL backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.backend_contract_business_support import (
    assert_allowlisted_profile_kind_pairs,
    assert_embedding_transition_contract,
    assert_udb_mutation_idempotency,
)
from services.brain.tests.backend_contract_cell_support import assert_cell_contract


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_embedding_queue_parity(postgres_store: PostgresBrainStore) -> None:
    await assert_embedding_transition_contract(postgres_store, tenant_id=f"postgres-embed-{uuid4().hex}")


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_business_contract(postgres_store: PostgresBrainStore) -> None:
    tenant_id = f"postgres-parity-{uuid4().hex}"
    await assert_cell_contract(postgres_store, tenant_id=tenant_id)
    await assert_udb_mutation_idempotency(postgres_store, tenant_id=tenant_id)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_accepts_every_allowlisted_profile_kind_pair(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_allowlisted_profile_kind_pairs(postgres_store, tenant_id="profile-proof-postgres")
