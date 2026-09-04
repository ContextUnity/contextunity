"""Live Redis checkpoint persistence through the public provider."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio
from contextunity.router.cortex.services.redis_saver import RedisCheckpointSaver
from contextunity.router.modules.providers.redis import RedisProvider
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import Checkpoint

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest_asyncio.fixture
async def live_redis_provider() -> AsyncIterator[RedisProvider]:
    """Connect to the configured Redis endpoint through the public provider."""
    provider = RedisProvider.from_url(os.environ.get("CU_TEST_REDIS_URL", "redis://127.0.0.1:6379/15"))
    await provider.connect()
    probe_key = f"test:checkpoint:probe:{uuid4()}"
    await provider.set(probe_key, "ready", ex=30)
    if await provider.get(probe_key) != "ready":
        await provider.close()
        pytest.fail("a reachable Redis service is required for this live checkpoint lane")
    await provider.delete(probe_key)
    try:
        yield provider
    finally:
        await provider.close()


def _valid_checkpoint() -> Checkpoint:
    return {
        "v": 1,
        "id": "ckpt-integration-1",
        "ts": "2026-06-04T12:00:00Z",
        "channel_values": {"messages": []},
        "channel_versions": {"messages": 1},
        "versions_seen": {"__start__": {"messages": 0}},
        "updated_channels": ["messages"],
    }


@pytest.mark.asyncio
async def test_redis_checkpoint_saver_aput_aget_round_trip(
    live_redis_provider: RedisProvider,
) -> None:
    key_prefix = f"test:checkpoint:{uuid4()}:"
    saver = RedisCheckpointSaver(redis=live_redis_provider, key_prefix=key_prefix)
    config: RunnableConfig = {"configurable": {"thread_id": "thread-42", "checkpoint_ns": "dispatcher"}}
    updated = await saver.aput(config, _valid_checkpoint(), {"source": "loop", "step": 1}, {"messages": 1})
    try:
        loaded = await saver.aget_tuple(updated)
        assert loaded is not None
        assert loaded.checkpoint["id"] == "ckpt-integration-1"
        assert loaded.metadata.get("source") == "loop"
    finally:
        await live_redis_provider.delete(f"{key_prefix}thread-42:dispatcher")


@pytest.mark.asyncio
async def test_redis_checkpoint_saver_rejects_invalid_stored_shape(
    live_redis_provider: RedisProvider,
) -> None:
    key_prefix = f"test:checkpoint:{uuid4()}:"
    saver = RedisCheckpointSaver(redis=live_redis_provider, key_prefix=key_prefix)
    key = f"{key_prefix}thread-bad:default"
    await live_redis_provider.set(key, '{"checkpoint": {"v": 1}, "metadata": {}}')
    try:
        assert await saver.aget_tuple({"configurable": {"thread_id": "thread-bad"}}) is None
    finally:
        await live_redis_provider.delete(key)
