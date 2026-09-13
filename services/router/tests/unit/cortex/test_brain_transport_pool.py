"""Ownership and lifecycle tests for Router's pooled Brain transports."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock

import grpc.aio
import pytest
from contextunity.core import ContextToken, grpc_utils
from contextunity.core.sdk import BrainClient

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.compiler.platform_tools.brain import transport_pool
from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import (
    BrainTransportPool,
)


@pytest.fixture()
def router_config() -> Generator[RouterConfig]:
    """Install a deterministic Router config for SDK facade construction."""
    config = RouterConfig.model_validate({"redis": {"enabled": False, "url": ""}})
    set_core_config(config)
    yield config
    reset_core_config()


def token(tenant_id: str, token_id: str) -> ContextToken:
    """Build one user token scoped to exactly one tenant."""
    return ContextToken(
        token_id=token_id,
        permissions=("brain:read",),
        allowed_tenants=(tenant_id,),
        user_id=f"user-{tenant_id}",
        agent_id="router-test",
    )


def install_targets(
    monkeypatch: pytest.MonkeyPatch,
    targets: dict[str, str],
) -> None:
    """Resolve test tenants through the same pre-pool discovery seam."""

    def resolve(
        service_type: str,
        *,
        configured_host: str = "",
        default_host: str = "",
        tenant_id: str | None = None,
    ) -> str:
        assert service_type == "brain"
        assert configured_host == ""
        return targets.get(tenant_id or "", default_host)

    monkeypatch.setattr(transport_pool, "resolve_service_endpoint", resolve)


def install_channels(
    monkeypatch: pytest.MonkeyPatch,
) -> list[AsyncMock]:
    """Create observable fake channels behind the unavailable network boundary."""
    channels: list[AsyncMock] = []

    def create_channel(_target: str) -> AsyncMock:
        channel = AsyncMock(spec=grpc.aio.Channel)
        channels.append(channel)
        return channel

    monkeypatch.setattr(grpc_utils, "create_channel", create_channel)
    return channels


def make_pool(
    config: RouterConfig, *, resolved_brain_host: str = "brain-default:50051"
) -> BrainTransportPool:
    """Create a process pool from its startup endpoint and TLS snapshot."""
    return BrainTransportPool(
        channel_config=config,
        configured_brain_host="localhost:50051",
        resolved_brain_host=resolved_brain_host,
    )


@pytest.mark.asyncio
async def test_same_target_shares_transport_and_fresh_facades_keep_token_binding(
    monkeypatch: pytest.MonkeyPatch,
    router_config: RouterConfig,
) -> None:
    install_targets(monkeypatch, {"acme": "brain-a:50051", "globex": "brain-a:50051"})
    channels = install_channels(monkeypatch)
    pool = make_pool(router_config)
    acme_token = token("acme", "token-a")
    globex_token = token("globex", "token-b")
    first_client: BrainClient | None = None
    second_client: BrainClient

    with pytest.raises(ConnectionError, match="ordinary RPC failure"):
        async with pool.acquire("acme", acme_token) as client:
            assert isinstance(client, BrainClient)
            first_client = client
            raise ConnectionError("ordinary RPC failure")

    async with pool.acquire("globex", globex_token) as client:
        assert isinstance(client, BrainClient)
        second_client = client

    assert first_client is not None
    assert first_client is not second_client
    assert first_client.channel is second_client.channel
    assert first_client.token is acme_token
    assert second_client.token is globex_token
    assert len(channels) == 1

    await pool.close()
    channels[0].close.assert_awaited_once()


@pytest.mark.asyncio
async def test_different_resolved_targets_own_distinct_transports(
    monkeypatch: pytest.MonkeyPatch,
    router_config: RouterConfig,
) -> None:
    install_targets(monkeypatch, {"acme": "brain-a:50051", "globex": "brain-b:50051"})
    channels = install_channels(monkeypatch)
    pool = make_pool(router_config)

    async with pool.acquire("acme", token("acme", "token-a")) as acme_client:
        async with pool.acquire("globex", token("globex", "token-b")) as globex_client:
            assert isinstance(acme_client, BrainClient)
            assert isinstance(globex_client, BrainClient)
            assert acme_client.channel is not globex_client.channel
            assert acme_client.host == "brain-a:50051"
            assert globex_client.host == "brain-b:50051"

    assert len(channels) == 2
    await pool.close()
    for channel in channels:
        channel.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_transport_creation_failure_is_not_cached_and_can_be_retried(
    monkeypatch: pytest.MonkeyPatch,
    router_config: RouterConfig,
) -> None:
    install_targets(monkeypatch, {"acme": "brain-a:50051"})
    channels = install_channels(monkeypatch)
    pool = make_pool(router_config)
    real_create_channel = grpc_utils.create_channel
    attempts = 0

    def fail_once(target: str) -> grpc.aio.Channel:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("channel creation failed")
        return real_create_channel(target)

    monkeypatch.setattr(grpc_utils, "create_channel", fail_once)
    access_token = token("acme", "token-a")

    with pytest.raises(OSError, match="channel creation failed"):
        async with pool.acquire("acme", access_token):
            pytest.fail("transport creation should fail before leasing")

    async with pool.acquire("acme", access_token) as client:
        assert isinstance(client, BrainClient)

    assert attempts == 2
    assert len(channels) == 1
    await pool.close()
    channels[0].close.assert_awaited_once()


@pytest.mark.asyncio
async def test_shutdown_rejects_acquires_drains_leases_and_closes_once(
    monkeypatch: pytest.MonkeyPatch,
    router_config: RouterConfig,
) -> None:
    install_targets(monkeypatch, {"acme": "brain-a:50051"})
    channels = install_channels(monkeypatch)
    pool = make_pool(router_config)
    access_token = token("acme", "token-a")
    lease_entered = asyncio.Event()
    release_lease = asyncio.Event()

    async def hold_lease() -> None:
        async with pool.acquire("acme", access_token):
            lease_entered.set()
            await release_lease.wait()

    lease_task = asyncio.create_task(hold_lease())
    await lease_entered.wait()
    await pool.begin_shutdown()

    with pytest.raises(RuntimeError, match="pool is closing"):
        async with pool.acquire("acme", access_token):
            pytest.fail("closing pool must reject new leases")

    close_task = asyncio.create_task(pool.close())
    await asyncio.sleep(0)
    assert not close_task.done()
    release_lease.set()
    await lease_task
    await close_task
    await pool.close()

    assert len(channels) == 1
    channels[0].close.assert_awaited_once()
    with pytest.raises(RuntimeError, match="pool is closed"):
        async with pool.acquire("acme", access_token):
            pytest.fail("closed pool must reject new leases")
