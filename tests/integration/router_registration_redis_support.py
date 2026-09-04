"""Live Redis support owned by Router's root integration lane."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import uuid4

import pytest
import pytest_asyncio
from contextunity.router.service.registration_redis import (
    AsyncRegistrationRedisClient,
    RegistrationRedisStore,
)


@dataclass(frozen=True)
class LiveRegistrationStore:
    client: AsyncRegistrationRedisClient
    store: RegistrationRedisStore


@pytest_asyncio.fixture
async def live_registration_store() -> AsyncIterator[LiveRegistrationStore]:
    """Require real Redis through the production transaction client."""
    client = AsyncRegistrationRedisClient(os.environ.get("CU_TEST_REDIS_URL", "redis://127.0.0.1:6379/15"))
    prefix = f"test:registration:{uuid4()}"
    store = RegistrationRedisStore(client, prefix=prefix)
    probe_key = f"{prefix}:probe"
    await client.set(probe_key, "ready")
    if await client.get(probe_key) != "ready":
        await client.aclose()
        pytest.fail("a reachable Redis service is required for this live registration lane")
    await client.delete(probe_key)
    try:
        yield LiveRegistrationStore(client=client, store=store)
    finally:
        await client.delete(
            store.project_key("sample_project-platform"),
            f"{store.project_key('sample_project-platform')}:hash",
            f"{store.project_key('sample_project-platform')}:sidecar",
            store.project_key("foreign:project"),
        )
        await store.close()
