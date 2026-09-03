"""Live PostgreSQL graph replay-limit contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.test_backend_contract_graph_replay_limits import (
    assert_accepted_current_enqueues_before_a_following_replacement,
    assert_exact_replay_survives_c0_limit_narrowing,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_accepted_current_enqueues_before_a_following_replacement(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_accepted_current_enqueues_before_a_following_replacement(
        postgres_store,
        tenant_id=f"postgres-atomic-graph-{uuid4().hex}",
    )


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_exact_replay_survives_c0_limit_narrowing(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_exact_replay_survives_c0_limit_narrowing(
        postgres_store,
        tenant_id=f"postgres-replay-limit-{uuid4().hex}",
    )
