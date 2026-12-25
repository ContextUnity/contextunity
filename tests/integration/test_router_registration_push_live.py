"""Live Redis replay contract for public Router registration gRPC."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import grpc
import pytest
from contextunity.core import TokenBuilder
from contextunity.core.sdk.payload import get_str
from contextunity.router.core.config import get_core_config as get_router_config
from contextunity.router.service.registration_redis import open_registration_redis_store

from tests.integration_inproc.router.harness import DEFAULT_LIVE_REDIS_URL
from tests.integration_inproc.router_registration_push_support import (
    RegistrationClient,
    registration_bundle,
    registration_server,
    registration_signing_backend,
    token_builder,
)

_FIXTURES = (registration_signing_backend, token_builder)
pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_register_manifest_live_redis_replays_and_keeps_prior_transaction(
    monkeypatch: pytest.MonkeyPatch,
    token_builder: TokenBuilder,
    registration_signing_backend: Callable[[str], None],
) -> None:
    config = get_router_config()
    monkeypatch.setattr(config.redis, "enabled", True)
    monkeypatch.setattr(config.redis, "url", DEFAULT_LIVE_REDIS_URL)
    project_id = f"registration-push-project-{uuid.uuid4().hex}"
    bundle = registration_bundle(project_id=project_id)
    registration_signing_backend(project_id)

    store = await open_registration_redis_store()
    assert store is not None
    try:
        await store.remove(project_id)
        async with registration_server(config) as first_addr:
            first_client = RegistrationClient(first_addr, token_builder)
            try:
                with pytest.raises(grpc.aio.AioRpcError) as denied:
                    await first_client.register(
                        bundle,
                        token_project_id=f"stale-{project_id}",
                    )
                assert denied.value.code() is grpc.StatusCode.PERMISSION_DENIED
                first = await first_client.register(bundle)
                invalid = dict(bundle)
                invalid["default_graph"] = "unknown-graph"
                with pytest.raises(grpc.aio.AioRpcError):
                    await first_client.register(invalid)
            finally:
                await first_client.close()

        assert first["hash_matched"] is False
        persisted_hash = await store.read_hash(project_id)
        assert persisted_hash is not None
        assert await store.load_payload(store.project_key(project_id)) is not None

        async with registration_server(config) as replay_addr:
            replay_client = RegistrationClient(replay_addr, token_builder)
            try:
                replay = await replay_client.register(bundle)
            finally:
                await replay_client.close()

        assert replay["hash_matched"] is True
        assert get_str(replay, "graph") == "registration-push-graph"
        assert await store.read_hash(project_id) == persisted_hash
    finally:
        await store.remove(project_id)
        await store.close()
