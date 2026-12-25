"""A composed Router suite releases every started server when a later one fails to start."""

from __future__ import annotations

import socket
from contextlib import AbstractAsyncContextManager

import grpc
import pytest
from contextunity.brain.core.config import get_core_config as get_brain_config
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.signing import get_signing_backend

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.loopback import serve_loopback
from tests.integration_inproc.router.harness import RouterHarness, StaticModelRegistry
from tests.integration_inproc.threaded_server import serve_in_thread

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _StartupError(RuntimeError):
    pass


class _FailingModelRegistry(StaticModelRegistry):
    """Raise while ``RouterHarness`` is starting."""

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _FailingModelRegistry:
        _ = monkeypatch
        raise _StartupError("router did not start")


def _failing_brain(_storage: SqliteBrainStore) -> BrainService:
    raise _StartupError("brain did not start")


def _assert_refused(address: str) -> None:
    host, port = address.rsplit(":", 1)
    with pytest.raises(ConnectionRefusedError), socket.create_connection((host, int(port)), timeout=1.0):
        pass


@pytest.mark.asyncio
async def test_router_startup_failure_stops_the_started_brain() -> None:
    brain_config = get_brain_config()
    addresses: list[str] = []

    with pytest.raises(_StartupError, match="router did not start"):
        async with BrainHarness() as brain:
            addresses.append(brain.address)
            async with RouterHarness(model_registry=_FailingModelRegistry()):
                pytest.fail("Router started")

    _assert_refused(addresses[0])
    assert get_brain_config() is brain_config


@pytest.mark.asyncio
async def test_brain_startup_failure_stops_the_started_router() -> None:
    signing_backend = get_signing_backend()
    addresses: list[str] = []

    with pytest.raises(_StartupError, match="brain did not start"):
        async with RouterHarness(platform_secret="composition-secret", redis_mode="disabled") as router:
            addresses.append(router.address)
            async with BrainHarness(service_factory=_failing_brain):
                pytest.fail("Brain started")

    _assert_refused(addresses[0])
    assert get_signing_backend() is signing_backend


def _fail_registration(_server: grpc.aio.Server) -> None:
    raise _StartupError("second service did not start")


def _serve_nothing() -> AbstractAsyncContextManager[str]:
    return serve_loopback(lambda _server: None)


def test_threaded_startup_failure_stops_the_started_server_and_keeps_the_error() -> None:
    """The background-thread composition used by the sync CLI suites (Shield or Router with Brain)."""
    addresses: list[str] = []

    with pytest.raises(_StartupError, match="second service did not start"):
        with serve_in_thread(_serve_nothing) as address:
            addresses.append(address)
            with serve_in_thread(lambda: serve_loopback(_fail_registration)):
                pytest.fail("Second server started")

    _assert_refused(addresses[0])
