"""ServiceHealthReader degradation reconciliation, store lifecycle and timeout bounds over loopback gRPC."""

from __future__ import annotations

import pytest
from contextunity.core.discovery import ServiceInfo
from contextunity.core.service_health import ServiceDegradationSnapshot
from contextunity.core.service_health import reader as reader_module
from contextunity.core.service_health.config import ResolvedServiceDegradationConfig
from contextunity.core.service_health.reader import ServiceHealthReader, ServiceHealthReaderTimeouts
from contextunity.core.service_health.redis import SnapshotReadResult
from pydantic import ValidationError

from tests.integration_inproc.core.service_health_reader_support import (
    IDENTITY,
    NOW,
    Store,
    degradation_signal,
    patch_discover,
    patch_discover_batches,
    patch_store,
    reader_config,
    registry_row,
    serving_worker,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("read_seconds", 60.1),
        ("dns_seconds", 30.1),
        ("discovery_seconds", 30.1),
        ("probe_seconds", 30.1),
    ),
)
def test_reader_timeouts_reject_excessive_finite_values(field: str, value: float) -> None:
    with pytest.raises(ValidationError) as error:
        ServiceHealthReaderTimeouts(**{field: value})
    assert error.value.errors(include_url=False)[0]["loc"] == (field,)


@pytest.mark.asyncio
async def test_reader_reconciles_active_then_observed_recovery_without_changing_liveness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = ServiceDegradationSnapshot(
        identity=IDENTITY, revision=1, updated_at=NOW, signals=(degradation_signal(),)
    )
    store = Store(
        [
            SnapshotReadResult.valid(snapshot),
            ConnectionError("Redis unavailable"),
            SnapshotReadResult.valid(snapshot.model_copy(update={"revision": 2, "signals": ()})),
        ]
    )
    patch_store(monkeypatch, store)
    async with serving_worker() as port:
        patch_discover(monkeypatch, [registry_row(endpoint=f"127.0.0.1:{port}")])
        reader = ServiceHealthReader(reader_config(degradation=True))
        active, unavailable, recovered = await reader.read(), await reader.read(), await reader.read()
    assert active[0].liveness == unavailable[0].liveness == recovered[0].liveness == "serving"
    assert (active[0].degradation, unavailable[0].degradation, recovered[0].degradation) == (
        "active",
        "unknown",
        "recovered",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "second", (SnapshotReadResult.absent(), SnapshotReadResult.invalid()), ids=("absent", "invalid")
)
async def test_invalid_snapshot_never_becomes_recovered_and_disappeared_runtime_is_pruned(
    monkeypatch: pytest.MonkeyPatch, second: SnapshotReadResult
) -> None:
    active = ServiceDegradationSnapshot(identity=IDENTITY, revision=1, updated_at=NOW, signals=(degradation_signal(),))
    store = Store(
        [
            SnapshotReadResult.valid(active),
            second,
            SnapshotReadResult.valid(active.model_copy(update={"revision": 2, "signals": ()})),
        ]
    )
    patch_store(monkeypatch, store)
    batches: list[list[ServiceInfo]] = []
    patch_discover_batches(monkeypatch, batches)
    async with serving_worker() as port:
        peer = registry_row(endpoint=f"127.0.0.1:{port}")
        batches.extend([[peer], [peer], [], [peer]])
        reader = ServiceHealthReader(reader_config(degradation=True))
        assert (await reader.read())[0].degradation == "active"
        assert (await reader.read())[0].degradation == "unknown"
        assert await reader.read() == ()
        assert (await reader.read())[0].degradation == "recovered"


@pytest.mark.asyncio
async def test_reader_reuses_store_reconnects_after_failure_and_closes_once(monkeypatch: pytest.MonkeyPatch) -> None:
    class ClosingStore(Store):
        def __init__(self, snapshots: list[SnapshotReadResult | Exception]) -> None:
            super().__init__(snapshots)
            self.close_calls = 0

        async def close(self) -> None:
            self.close_calls += 1

    created: list[ClosingStore] = []
    first, second = (
        ClosingStore([ConnectionError("redis unavailable")]),
        ClosingStore([SnapshotReadResult.invalid(), SnapshotReadResult.invalid()]),
    )

    async def factory(_config: ResolvedServiceDegradationConfig) -> ClosingStore:
        store = first if not created else second
        created.append(store)
        return store

    monkeypatch.setattr(reader_module, "create_redis_degradation_store", factory)
    async with serving_worker() as port:
        patch_discover(monkeypatch, [registry_row(endpoint=f"127.0.0.1:{port}")])
        reader = ServiceHealthReader(reader_config(degradation=True))
        await reader.read()
        await reader.read()
        await reader.read()
        await reader.aclose()
    assert created == [first, second]
    assert (first.close_calls, second.close_calls) == (1, 1)
