"""Live PostgreSQL Conversation History storage scenarios."""

from __future__ import annotations

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.conversation_history_storage_support import (
    assert_append_duplicate_and_conflict_are_durable,
    assert_projection_pagination_stats_and_retention_match,
    assert_query_projections_are_tenant_scoped_and_typed,
    assert_session_projection_applies_the_optional_user_constraint,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_append_duplicate_and_conflict_are_durable(postgres_store: PostgresBrainStore) -> None:
    await assert_append_duplicate_and_conflict_are_durable(postgres_store)


@pytest.mark.asyncio
async def test_query_projections_are_tenant_scoped_and_typed(postgres_store: PostgresBrainStore) -> None:
    await assert_query_projections_are_tenant_scoped_and_typed(postgres_store)


@pytest.mark.asyncio
async def test_session_projection_applies_the_optional_user_constraint(postgres_store: PostgresBrainStore) -> None:
    await assert_session_projection_applies_the_optional_user_constraint(postgres_store)


@pytest.mark.asyncio
async def test_projection_pagination_stats_and_retention_match(postgres_store: PostgresBrainStore) -> None:
    await assert_projection_pagination_stats_and_retention_match(postgres_store)
