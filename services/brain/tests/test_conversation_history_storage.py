"""SQLite Conversation History storage scenarios."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from services.brain.tests.conversation_history_storage_support import (
    ConversationStore,
    assert_append_duplicate_and_conflict_are_durable,
    assert_projection_pagination_stats_and_retention_match,
    assert_query_projections_are_tenant_scoped_and_typed,
    assert_session_projection_applies_the_optional_user_constraint,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest_asyncio.fixture
async def backend_store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> AsyncIterator[ConversationStore]:
    del request
    yield SqliteBrainStore(str(tmp_path / "brain.sqlite3"))


@pytest.mark.asyncio
async def test_append_duplicate_and_conflict_are_durable(
    backend_store: ConversationStore,
) -> None:
    await assert_append_duplicate_and_conflict_are_durable(backend_store)


@pytest.mark.asyncio
async def test_query_projections_are_tenant_scoped_and_typed(
    backend_store: ConversationStore,
) -> None:
    await assert_query_projections_are_tenant_scoped_and_typed(backend_store)


@pytest.mark.asyncio
async def test_session_projection_applies_the_optional_user_constraint(
    backend_store: ConversationStore,
) -> None:
    await assert_session_projection_applies_the_optional_user_constraint(backend_store)


@pytest.mark.asyncio
async def test_projection_pagination_stats_and_retention_match(
    backend_store: ConversationStore,
) -> None:
    await assert_projection_pagination_stats_and_retention_match(backend_store)
