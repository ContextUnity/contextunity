"""Live PostgreSQL currentness-consumer contract behavior."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.backend_contract_currentness_consumers_support import (
    assert_replaced_source_is_absent_from_all_currentness_consumers,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_replaced_source_is_absent_from_all_currentness_consumers(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_replaced_source_is_absent_from_all_currentness_consumers(
        postgres_store,
        tenant_id=f"postgres-wave2-currentness-{uuid4().hex}",
    )
