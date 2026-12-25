"""Release guarantees of the Brain harness and the generic loopback context."""

from __future__ import annotations

import socket

import grpc
import pytest
from contextunity.brain.core.config import get_core_config
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore

from tests.integration_inproc.brain.harness import BrainHarness, InMemorySqliteBrainStore
from tests.integration_inproc.loopback import serve_loopback

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _InjectedFailure(Exception):
    """Fault raised by one lifecycle phase."""


async def _assert_next_harness_serves() -> None:
    async with BrainHarness() as harness, harness.client(role="reader") as client:
        assert await client.query_cells(tenant_id="tenant-a", user_id="user-a") == []


@pytest.mark.parametrize("phase", ["storage", "service", "body"])
async def test_failed_phase_restores_config_and_leaves_the_next_harness_usable(
    monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    config_before = get_core_config()
    storages: list[SqliteBrainStore] = []

    def fail_schema(_store: InMemorySqliteBrainStore) -> None:
        raise _InjectedFailure(phase)

    def build_service(storage: SqliteBrainStore) -> BrainService:
        storages.append(storage)
        if phase == "service":
            raise _InjectedFailure(phase)
        return BrainService(storage=storage)

    with monkeypatch.context() as patch:
        if phase == "storage":
            patch.setattr(InMemorySqliteBrainStore, "_init_schema", fail_schema)
        with pytest.raises(_InjectedFailure, match=phase):
            async with BrainHarness(service_factory=build_service) as harness:
                assert get_core_config() is harness.config
                raise _InjectedFailure(phase)

    assert get_core_config() is config_before
    for storage in storages:
        with pytest.raises(RuntimeError, match="closed"):
            storage.get_sqlite_connection()
    await _assert_next_harness_serves()


async def test_injected_storage_stays_open_for_its_owner_after_exit() -> None:
    store = InMemorySqliteBrainStore()
    try:
        async with BrainHarness(storage=store) as harness:
            assert harness.storage is store
            await store.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="owned by the caller")
        assert [cell["content"] for cell in await store.query_cells(tenant_id="tenant-a")] == ["owned by the caller"]
    finally:
        await store.close()


@pytest.mark.parametrize("fail_registration", [True, False], ids=["registration", "body"])
async def test_loopback_releases_its_server_on_failure(fail_registration: bool) -> None:
    addresses: list[str] = []

    def register(_server: grpc.aio.Server) -> None:
        if fail_registration:
            raise _InjectedFailure("loopback")

    with pytest.raises(_InjectedFailure, match="loopback"):
        async with serve_loopback(register) as address:
            addresses.append(address)
            raise _InjectedFailure("loopback")

    assert len(addresses) == (0 if fail_registration else 1)
    for address in addresses:
        host, _, port = address.rpartition(":")
        with pytest.raises(ConnectionRefusedError):
            socket.create_connection((host, int(port)), timeout=1).close()
