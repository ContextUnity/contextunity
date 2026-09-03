from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from contextunity.shield.config import load_shield_config
from fakeredis import FakeAsyncRedis

from tests.integration_inproc.shield.tenant_transport_context import ShieldTransport


@pytest.fixture
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> FakeAsyncRedis:
    """Provide the configured Redis boundary without opening external state."""
    redis = FakeAsyncRedis(decode_responses=True)

    def from_url(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
        return redis

    monkeypatch.setattr("redis.asyncio.from_url", from_url)
    return redis


@pytest.fixture
async def shield_transport(shield_grpc_addr: str, fake_redis: FakeAsyncRedis) -> AsyncIterator[ShieldTransport]:
    """Adapt the canonical root Shield server to the moved transport helpers."""
    config = load_shield_config()
    yield ShieldTransport(
        shield_grpc_addr,
        Path(config.shield_db_path),
        config.shield_master_key,
    )


@pytest.fixture
async def shield(shield_transport: ShieldTransport) -> ShieldTransport:
    """Expose the canonical transport without provisioning module-specific data."""
    return shield_transport
