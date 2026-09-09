"""Fixtures for root-owned live Brain PostgreSQL integration tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from uuid import uuid4

import pytest_asyncio
from contextunity.brain.storage.postgres import PostgresBrainStore

from .support import migrated_postgres_store


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore]:
    """Yield an isolated migrated store using the root-owned DSN fixture."""
    schema = f"root_brain_integration_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        yield store


@pytest_asyncio.fixture
async def concurrent_postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore]:
    """Yield a migrated store with mutation holders, contenders, and an observer."""
    schema = f"root_brain_integration_concurrent_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_max_size=4) as store:
        yield store
