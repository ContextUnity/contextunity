"""Public Redis RESP, registry fencing, store fail-closed, and publisher seams."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import pytest
from contextunity.core.discovery.async_client import (
    AsyncRedisCommandClient,
    RedisCommandError,
    RedisCommandPart,
    RedisResponse,
)
from contextunity.core.discovery.config import redis_key
from contextunity.core.discovery.services import deregister_service, register_service
from contextunity.core.narrowing import as_int, as_json_dict, as_str, await_object, object_attr
from contextunity.core.service_health import (
    ServiceDegradationCode,
    ServiceDegradationSnapshot,
    ServiceDegradationTransition,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.models import ServiceDegradationSignal
from contextunity.core.service_health.publisher import ServiceDegradationPublisher
from contextunity.core.service_health.redis import RedisServiceDegradationStore, SnapshotReadResult
from fakeredis import FakeAsyncRedis, FakeServer
from pydantic import TypeAdapter

_LIST_OBJECT = TypeAdapter(list[object])
_OLD = UUID("00000000-0000-4000-8000-000000000001")
_NEW = UUID("00000000-0000-4000-8000-000000000002")
_NOW = datetime(2026, 7, 20, 15, 30, tzinfo=UTC)
_CLIENT_DEADLINE_SECONDS = 0.2
_CLEANUP_DEADLINE_SECONDS = 0.2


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


def _degradation_config(
    *,
    max_snapshot_bytes: int = 8192,
    snapshot_ttl_seconds: int = 15,
) -> ResolvedServiceDegradationConfig:
    return ResolvedServiceDegradationConfig(
        environment="local",
        redis_url="redis://unit/0",
        snapshot_ttl_seconds=snapshot_ttl_seconds,
        refresh_interval_seconds=2,
        connect_timeout_seconds=0.5,
        io_timeout_seconds=1.0,
        max_active_signals=16,
        max_snapshot_bytes=max_snapshot_bytes,
    )


def _snapshot(
    identity: ServiceRuntimeIdentity,
    *,
    revision: int = 1,
    updated_at: datetime | None = None,
) -> ServiceDegradationSnapshot:
    observed = updated_at or _NOW
    return ServiceDegradationSnapshot(
        identity=identity,
        revision=revision,
        updated_at=observed,
        signals=(
            ServiceDegradationSignal(
                component="brain_embedding",
                code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
                severity="critical",
                first_observed_at=observed,
                last_observed_at=observed,
                count=1,
            ),
        ),
    )


class _ScriptedRedis:
    def __init__(self, responses: list[RedisResponse]) -> None:
        self._responses = responses
        self.eval_count = 0
        self.closed = False

    async def eval(self, script: str, numkeys: int, *args: RedisCommandPart) -> RedisResponse:
        self.eval_count += 1
        if not self._responses:
            raise AssertionError("unexpected Redis eval")
        return self._responses.pop(0)

    async def aclose(self) -> None:
        self.closed = True


class _SnapshotStore:
    def __init__(
        self,
        *,
        succeeds: bool = True,
        results: list[bool] | None = None,
    ) -> None:
        self.succeeds = succeeds
        self.results = list(results or [])
        self.snapshots: list[ServiceDegradationSnapshot] = []
        self.closed = False

    async def write_snapshot(self, snapshot: ServiceDegradationSnapshot) -> bool:
        self.snapshots.append(snapshot)
        return self.results.pop(0) if self.results else self.succeeds

    async def close(self) -> None:
        self.closed = True


@asynccontextmanager
async def _rejecting_resp_peer(wire: bytes) -> AsyncGenerator[int]:
    async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with suppress(Exception):
            _ = await asyncio.wait_for(reader.read(4096), timeout=_CLIENT_DEADLINE_SECONDS)
        writer.write(wire)
        await writer.drain()
        writer.close()
        with suppress(Exception):
            await writer.wait_closed()

    server = await asyncio.start_server(_handle, "127.0.0.1", 0)
    sockets = server.sockets
    if not sockets:
        raise RuntimeError("RESP peer did not bind")
    port = sockets[0].getsockname()[1]
    if not isinstance(port, int):
        raise TypeError("RESP peer port")
    try:
        yield port
    finally:
        server.close()
        await server.wait_closed()


def _resp_bulk(value: str | bytes) -> bytes:
    raw = value if isinstance(value, bytes) else value.encode("utf-8")
    return f"${len(raw)}\r\n".encode() + raw + b"\r\n"


def _resp_encode(value: object) -> bytes:
    if value is None:
        return b"$-1\r\n"
    if isinstance(value, bool):
        return b":1\r\n" if value else b":0\r\n"
    if isinstance(value, int):
        return f":{value}\r\n".encode()
    if isinstance(value, (str, bytes)):
        return _resp_bulk(value)
    items = _LIST_OBJECT.validate_python(value)
    chunks = [f"*{len(items)}\r\n".encode()]
    for item in items:
        chunks.append(_resp_encode(item))
    return b"".join(chunks)


async def _read_resp_command(reader: asyncio.StreamReader) -> list[bytes]:
    header = await reader.readline()
    if not header.startswith(b"*"):
        raise RedisCommandError("invalid Redis command array")
    count = as_int(int(header[1:-2]))
    parts: list[bytes] = []
    for _ in range(count):
        size_line = await reader.readline()
        length = as_int(int(size_line[1:-2]))
        payload = await reader.readexactly(length)
        _ = await reader.readexactly(2)
        parts.append(payload)
    return parts


async def _dispatch_resp(redis: FakeAsyncRedis, command: list[bytes]) -> bytes:
    name = command[0].decode("utf-8").upper()
    if name == "PING":
        return b"+PONG\r\n"
    if name == "SETEX" and len(command) == 4:
        _ = await redis.setex(command[1].decode("utf-8"), as_int(int(command[2])), command[3].decode("utf-8"))
        return b"+OK\r\n"
    if name == "GET" and len(command) == 2:
        value = await redis.get(command[1].decode("utf-8"))
        if value is None:
            return b"$-1\r\n"
        return _resp_bulk(value if isinstance(value, bytes) else as_str(value))
    if name == "DEL" and len(command) == 2:
        deleted = await redis.delete(command[1].decode("utf-8"))
        return _resp_encode(as_int(deleted))
    if name == "EVAL" and len(command) >= 3:
        script = command[1].decode("utf-8")
        numkeys = as_int(int(command[2]))
        args = [part.decode("utf-8") for part in command[3:]]
        evaluate = object_attr(redis, "eval")
        if not callable(evaluate):
            raise TypeError("fakeredis eval missing")
        return _resp_encode(await await_object(evaluate(script, numkeys, *args)))
    raise RedisCommandError("unsupported Redis command")


@asynccontextmanager
async def _fakeredis_url() -> AsyncGenerator[str]:
    redis = FakeAsyncRedis(server=FakeServer(), decode_responses=True)

    async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                command = await _read_resp_command(reader)
                writer.write(await _dispatch_resp(redis, command))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError, RedisCommandError):
            pass
        finally:
            writer.close()
            with suppress(Exception):
                await writer.wait_closed()

    server = await asyncio.start_server(_handle, "127.0.0.1", 0)
    sockets = server.sockets
    if not sockets:
        raise RuntimeError("fakeredis RESP peer did not bind")
    port = sockets[0].getsockname()[1]
    if not isinstance(port, int):
        raise TypeError("fakeredis RESP peer port")
    try:
        yield f"redis://127.0.0.1:{port}"
    finally:
        server.close()
        await server.wait_closed()
        await redis.aclose()


async def _cancel_heartbeat(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    _ = task.cancel()
    with suppress(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=_CLEANUP_DEADLINE_SECONDS)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "wire",
    (
        b"$70000\r\n",
        b"$-2\r\n",
        (b"*1\r\n" * 17) + b"$0\r\n\r\n",
    ),
)
async def test_resp_client_rejects_oversized_invalid_or_deep_frames_before_body(
    wire: bytes,
) -> None:
    async with _rejecting_resp_peer(wire) as port:
        client = AsyncRedisCommandClient(
            f"redis://127.0.0.1:{port}",
            connect_timeout=_CLIENT_DEADLINE_SECONDS,
            io_timeout=_CLIENT_DEADLINE_SECONDS,
        )
        with pytest.raises(RedisCommandError):
            _ = await client.ping()


@pytest.mark.asyncio
async def test_register_and_deregister_are_fenced_by_runtime_uuid() -> None:
    key = redis_key("worker", "default")
    old = _identity(_OLD)
    new = _identity(_NEW)
    async with _fakeredis_url() as url:
        reader = AsyncRedisCommandClient(url, connect_timeout=1.0, io_timeout=1.0)
        old_task = await register_service(
            "worker",
            "default",
            "127.0.0.1:50052",
            url,
            tenants=["tenant-a"],
            metadata={"port": 50052},
            identity=old,
        )
        try:
            assert old_task is not None
            claimed = as_json_dict(json.loads(as_str(await reader.get(key))))
            assert claimed["runtime_id"] == str(_OLD)
            assert claimed["transport"] == "grpc"
            assert claimed["health_service"] == "contextunity.worker.WorkerService"
            assert "health_path" not in claimed
            assert "environment" not in claimed
            new_task = await register_service(
                "worker",
                "default",
                "127.0.0.1:50052",
                url,
                tenants=[],
                metadata=None,
                identity=new,
            )
            assert new_task is not None
            try:
                assert not await deregister_service(
                    "worker",
                    "default",
                    url,
                    runtime_id=_OLD,
                )
                successor = as_json_dict(json.loads(as_str(await reader.get(key))))
                assert successor["runtime_id"] == str(_NEW)
                assert await deregister_service(
                    "worker",
                    "default",
                    url,
                    runtime_id=_NEW,
                )
                assert await reader.get(key) is None
            finally:
                await _cancel_heartbeat(new_task)
        finally:
            await _cancel_heartbeat(old_task)
            await reader.aclose()


@pytest.mark.asyncio
async def test_store_rejects_oversized_write_and_maps_fail_closed_reads() -> None:
    identity = _identity(_OLD)
    other = _identity(_NEW)
    active = _snapshot(identity)
    oversized = _ScriptedRedis([])
    oversized_store = RedisServiceDegradationStore(
        client=oversized,
        config=_degradation_config(max_snapshot_bytes=1),
    )
    assert not await oversized_store.write_snapshot(active)
    assert oversized.eval_count == 0
    await oversized_store.close()
    assert oversized.closed

    cases: tuple[tuple[RedisResponse, SnapshotReadResult], ...] = (
        (["absent"], SnapshotReadResult.absent()),
        (["stale_runtime"], SnapshotReadResult.stale_runtime()),
        (1, SnapshotReadResult.invalid()),
        (["snapshot"], SnapshotReadResult.invalid()),
        (["snapshot", "{not-json}"], SnapshotReadResult.invalid()),
        (["snapshot", _snapshot(other).model_dump_json()], SnapshotReadResult.invalid()),
        (
            ["snapshot", _snapshot(identity, updated_at=_NOW - timedelta(seconds=30)).model_dump_json()],
            SnapshotReadResult.invalid(),
        ),
        (["snapshot", active.model_dump_json()], SnapshotReadResult.valid(active)),
    )
    scripted = _ScriptedRedis([response for response, _expected in cases])
    store = RedisServiceDegradationStore(client=scripted, config=_degradation_config())
    for _response, expected in cases:
        assert await store.read_snapshot(identity, now=_NOW) == expected
    await store.close()
    assert scripted.closed
    assert scripted.eval_count == len(cases)


@pytest.mark.asyncio
async def test_publisher_deduplicates_and_recovered_removes_signal() -> None:
    store = _SnapshotStore()
    publisher = ServiceDegradationPublisher(
        identity=_identity(_OLD), store=store, max_active_signals=16, clock=lambda: _NOW
    )
    active = ServiceDegradationTransition(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        state="active",
    )
    recovered = active.model_copy(update={"state": "recovered"})

    assert await publisher.report(active)
    assert await publisher.report(active)
    assert await publisher.report(recovered)
    first, second, third = store.snapshots
    assert first.signals[0].count == 1
    assert second.signals[0].count == 2
    assert third.signals == ()
    assert [first.revision, second.revision, third.revision] == [1, 2, 3]
    await publisher.close()
    assert store.closed


@pytest.mark.asyncio
async def test_publisher_reports_one_full_snapshot_for_one_typed_status_batch() -> None:
    store = _SnapshotStore()
    publisher = ServiceDegradationPublisher(
        identity=_identity(_OLD), store=store, max_active_signals=16, clock=lambda: _NOW
    )
    pairs: tuple[tuple[ServiceDegradationCode, Literal["warning", "critical"]], ...] = (
        (ServiceDegradationCode.ROUTER_FAULT_SPOOL_BACKLOG, "warning"),
        (ServiceDegradationCode.ROUTER_FAULT_SPOOL_FULL, "critical"),
    )
    transitions = tuple(
        ServiceDegradationTransition(
            component="fault_spool",
            code=code,
            severity=severity,
            state="active",
        )
        for code, severity in pairs
    )
    assert await publisher.reconcile(transitions)
    assert await publisher.reconcile(transitions)
    assert len(store.snapshots) == 1
    assert {signal.code for signal in store.snapshots[0].signals} == {
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_BACKLOG,
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_FULL,
    }


@pytest.mark.asyncio
async def test_failed_recovery_delete_is_retried_until_projection_is_clean() -> None:
    cleaned = asyncio.Event()

    class _RetryStore(_SnapshotStore):
        async def write_snapshot(self, snapshot: ServiceDegradationSnapshot) -> bool:
            self.snapshots.append(snapshot)
            if len(self.snapshots) == 2:
                return False
            if snapshot.signals == ():
                cleaned.set()
            return True

    store = _RetryStore()
    publisher = ServiceDegradationPublisher(
        identity=_identity(_OLD), store=store, max_active_signals=16, clock=lambda: _NOW
    )
    active = ServiceDegradationTransition(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        state="active",
    )
    assert await publisher.report(active)
    assert not await publisher.report(active.model_copy(update={"state": "recovered"}))
    publisher.start(refresh_interval_seconds=0.01)
    await asyncio.wait_for(cleaned.wait(), timeout=1.0)
    await publisher.close()
    assert store.snapshots[-1].signals == ()
    assert store.closed


@pytest.mark.asyncio
async def test_publisher_submit_returns_before_a_stalled_projection_write() -> None:
    class _SlowStore(_SnapshotStore):
        def __init__(self) -> None:
            super().__init__()
            self.entered = asyncio.Event()
            self._stall = asyncio.Event()

        async def write_snapshot(self, snapshot: ServiceDegradationSnapshot) -> bool:
            self.snapshots.append(snapshot)
            if len(self.snapshots) == 1:
                self.entered.set()
                await self._stall.wait()
            return True

    store = _SlowStore()
    publisher = ServiceDegradationPublisher(
        identity=_identity(_OLD), store=store, max_active_signals=16, clock=lambda: _NOW
    )
    transition = ServiceDegradationTransition(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        state="active",
    )
    assert publisher.submit(transition)
    await asyncio.wait_for(store.entered.wait(), timeout=0.1)
    await asyncio.wait_for(publisher.close(), timeout=0.1)
    assert store.closed


@pytest.mark.asyncio
async def test_publisher_failure_is_fail_isolated() -> None:
    store = _SnapshotStore(succeeds=False)
    publisher = ServiceDegradationPublisher(
        identity=_identity(_OLD), store=store, max_active_signals=16, clock=lambda: _NOW
    )
    transition = ServiceDegradationTransition(
        component="brain_embedding",
        code=ServiceDegradationCode.BRAIN_EMBEDDING_VECTOR_BACKEND_UNAVAILABLE,
        severity="critical",
        state="active",
    )
    assert not await publisher.report(transition)
    await publisher.close()


pytestmark = pytest.mark.unit
