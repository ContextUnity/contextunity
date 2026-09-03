"""Fakeredis proof for runtime fencing, TTL, delete, hint, and invalid payload."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

import pytest
from contextunity.core.discovery.async_client import RedisCommandPart, RedisResponse
from contextunity.core.discovery.config import redis_key
from contextunity.core.narrowing import as_json_dict, as_str, optional_str_field
from contextunity.core.service_health import (
    ServiceDegradationCode,
    ServiceDegradationSignal,
    ServiceDegradationSnapshot,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.redis import RedisServiceDegradationStore, SnapshotReadResult, snapshot_key
from fakeredis import FakeAsyncRedis, FakeServer
from pydantic import TypeAdapter

_LIST_OBJECT = TypeAdapter(list[object])
_PUBSUB_DEADLINE_SECONDS = 0.1


def _as_redis_response(value: object) -> RedisResponse:
    if value is None or isinstance(value, (str, int, bytes)):
        return value
    return [_as_redis_response(item) for item in _LIST_OBJECT.validate_python(value)]


@runtime_checkable
class _FakeRedisSubscriber(Protocol):
    async def subscribe(self, *channels: str) -> object: ...

    async def get_message(
        self,
        *,
        ignore_subscribe_messages: bool,
        timeout: float,
    ) -> object: ...

    async def aclose(self) -> object: ...


@runtime_checkable
class _FakeRedisConnection(Protocol):
    async def execute_command(self, *args: object) -> object: ...

    async def aclose(self) -> object: ...


@runtime_checkable
class _FakeRedisAdmin(_FakeRedisConnection, Protocol):
    async def ping(self) -> object: ...

    async def setex(self, name: str, time: int, value: str) -> object: ...

    async def ttl(self, name: str) -> object: ...

    async def exists(self, *names: str) -> object: ...

    async def set(self, name: str, value: str) -> object: ...

    async def delete(self, *names: str) -> object: ...

    def pubsub(self) -> object: ...


def _require_fakeredis_admin(candidate: object) -> _FakeRedisAdmin:
    if not isinstance(candidate, _FakeRedisAdmin):
        raise TypeError("fakeredis client does not satisfy the Redis protocol")
    return candidate


def _require_fakeredis_connection(candidate: object) -> _FakeRedisConnection:
    if not isinstance(candidate, _FakeRedisConnection):
        raise TypeError("fakeredis client does not satisfy the Redis protocol")
    return candidate


def _fakeredis_admin(server: FakeServer) -> _FakeRedisAdmin:
    return _require_fakeredis_admin(FakeAsyncRedis(server=server, decode_responses=True))


def _fakeredis_connection(server: FakeServer) -> _FakeRedisConnection:
    return _require_fakeredis_connection(FakeAsyncRedis(server=server, decode_responses=True))


def _registry_record(identity: ServiceRuntimeIdentity) -> str:
    """Build the documented Redis registry record consumed by the store Lua fence."""
    return json.dumps(
        {
            "endpoint": "127.0.0.1:50052",
            "service": identity.service,
            "instance": identity.instance,
            "tenants": [],
            "runtime_id": str(identity.runtime_id),
            "transport": identity.target.transport,
            "health_service": identity.target.health_service,
        }
    )


async def _read_pubsub_hint(subscriber: _FakeRedisSubscriber, started: asyncio.Event) -> str | None:
    started.set()
    message = await subscriber.get_message(
        ignore_subscribe_messages=True,
        timeout=_PUBSUB_DEADLINE_SECONDS,
    )
    return optional_str_field(message, "data")


class _AsyncRedisAdapter:
    def __init__(self, client: _FakeRedisConnection) -> None:
        self._client = client

    async def eval(self, script: str, numkeys: int, *args: RedisCommandPart) -> RedisResponse:
        return _as_redis_response(await self._client.execute_command("EVAL", script, numkeys, *args))

    async def aclose(self) -> None:
        _ = await self._client.aclose()


def _identity(runtime_id: UUID) -> ServiceRuntimeIdentity:
    return ServiceRuntimeIdentity(
        environment="local",
        service="worker",
        instance="default",
        runtime_id=runtime_id,
        target=ServiceHealthTarget(
            transport="grpc",
            health_service="contextunity.worker.WorkerService",
        ),
    )


@pytest.mark.asyncio
async def test_fakeredis_snapshot_is_ttl_bounded_hinted_deleted_and_runtime_fenced() -> None:
    server = FakeServer()
    admin = _fakeredis_admin(server)
    store_client = _fakeredis_connection(server)
    assert await admin.ping() is True

    config = ResolvedServiceDegradationConfig(
        environment="local",
        redis_url="redis://fakeredis/0",
        snapshot_ttl_seconds=15,
        refresh_interval_seconds=2,
        connect_timeout_seconds=0.5,
        io_timeout_seconds=1.0,
        max_active_signals=16,
        max_snapshot_bytes=8192,
    )
    store = RedisServiceDegradationStore(client=_AsyncRedisAdapter(store_client), config=config)
    old = _identity(UUID("00000000-0000-4000-8000-000000000001"))
    new = _identity(UUID("00000000-0000-4000-8000-000000000002"))
    registry = redis_key("worker", "default")
    _ = await admin.setex(
        registry,
        30,
        _registry_record(old),
    )
    now = datetime.now(UTC)
    active = ServiceDegradationSnapshot(
        identity=old,
        revision=1,
        updated_at=now,
        signals=(
            ServiceDegradationSignal(
                component="brain_embedding",
                code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
                severity="critical",
                first_observed_at=now,
                last_observed_at=now,
                count=1,
            ),
        ),
    )
    channel = "contextunity:service-degradation:v1:local:changed"
    subscriber_candidate = admin.pubsub()
    if not isinstance(subscriber_candidate, _FakeRedisSubscriber):
        raise TypeError("fakeredis pubsub does not satisfy the Redis protocol")
    subscriber = subscriber_candidate
    _ = await subscriber.subscribe(channel)
    subscription_message = await subscriber.get_message(
        ignore_subscribe_messages=False,
        timeout=_PUBSUB_DEADLINE_SECONDS,
    )
    assert subscription_message is not None, "pubsub subscription acknowledgement did not arrive"
    hint_read_started = asyncio.Event()
    hint_task = asyncio.create_task(_read_pubsub_hint(subscriber, hint_read_started))
    cancellation_requested = False
    try:
        await asyncio.wait_for(hint_read_started.wait(), timeout=_PUBSUB_DEADLINE_SECONDS)
        assert await store.write_snapshot(active)
        hint_payload = await asyncio.wait_for(asyncio.shield(hint_task), timeout=_PUBSUB_DEADLINE_SECONDS)
    finally:
        if not hint_task.done():
            cancellation_requested = True
            hint_task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(hint_task), timeout=_PUBSUB_DEADLINE_SECONDS)
            except asyncio.CancelledError:
                pass
            except TimeoutError as exc:
                raise AssertionError("cancelled pubsub hint task did not finish within the deadline") from exc
        if not hint_task.done():
            raise AssertionError("pubsub hint task remained pending after cleanup")
        if cancellation_requested and not hint_task.cancelled():
            raise AssertionError("cancelled pubsub hint task completed without cancellation")
    assert await store.read_snapshot(old) == SnapshotReadResult.valid(active)
    ttl = await admin.ttl(snapshot_key(old))
    assert isinstance(ttl, int)
    assert 0 < ttl <= config.snapshot_ttl_seconds
    assert hint_payload is not None
    decoded = as_json_dict(json.loads(as_str(hint_payload)))
    identity = as_json_dict(decoded.get("identity"))
    assert identity["runtime_id"] == str(old.runtime_id)

    _ = await admin.setex(
        registry,
        30,
        _registry_record(new),
    )
    assert not await store.write_snapshot(active.model_copy(update={"revision": 2}))
    assert await store.read_snapshot(old) == SnapshotReadResult.stale_runtime()
    assert await admin.exists(snapshot_key(old)) == 1

    _ = await admin.setex(
        registry,
        30,
        _registry_record(old),
    )
    recovered = active.model_copy(update={"revision": 3, "signals": ()})
    assert await store.write_snapshot(recovered)
    assert await admin.exists(snapshot_key(old)) == 1
    assert await store.read_snapshot(old) == SnapshotReadResult.valid(recovered)
    _ = await admin.set(snapshot_key(old), "{not-json}")
    assert await store.read_snapshot(old) == SnapshotReadResult.invalid()
    _ = await admin.delete(registry)
    assert not await store.write_snapshot(active.model_copy(update={"revision": 4}))

    _ = await subscriber.aclose()
    await store.close()
    _ = await admin.aclose()
