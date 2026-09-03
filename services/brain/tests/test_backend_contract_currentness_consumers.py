"""SQLite currentness-consumer contract behavior."""

from __future__ import annotations

from uuid import uuid4

import pytest
from services.brain.tests.backend_contract_currentness_consumers_support import (
    assert_replaced_source_is_absent_from_all_currentness_consumers,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_replaced_source_is_absent_from_all_currentness_consumers(
    sqlite_store: SqliteBrainStore,
) -> None:
    await assert_replaced_source_is_absent_from_all_currentness_consumers(
        sqlite_store,
        tenant_id=f"sqlite-wave2-currentness-{uuid4().hex}",
    )
