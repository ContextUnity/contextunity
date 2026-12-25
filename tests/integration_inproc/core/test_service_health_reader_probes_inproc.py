"""ServiceHealthReader registry-row isolation and validated-address probing over loopback gRPC."""

from __future__ import annotations

import socket

import pytest
from contextunity.core.service_health import ServiceHealthTarget
from contextunity.core.service_health.reader import ServiceHealthReader, ServiceHealthReaderTimeouts

from tests.integration_inproc.core.service_health_reader_support import (
    RUNTIME_B,
    WORKER_TARGET,
    patch_discover,
    reader_config,
    registry_row,
    serving_worker,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
async def test_reader_skips_one_malformed_registry_row_without_losing_valid_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with serving_worker() as port:
        patch_discover(
            monkeypatch,
            [
                registry_row(endpoint=f"127.0.0.1:{port}", instance="INVALID/INSTANCE"),
                registry_row(endpoint=f"127.0.0.1:{port}"),
            ],
        )
        views = await ServiceHealthReader(reader_config()).read()
    assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [("default", "serving")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        pytest.param(("127.0.0.1",), "serving", id="single-address"),
        pytest.param(("::1", "127.0.0.1"), "serving", id="ipv6-loopback-first-without-listener"),
    ],
)
async def test_grpc_probe_reaches_validated_address_through_real_channel(
    monkeypatch: pytest.MonkeyPatch,
    answers: tuple[str, ...],
    expected: str,
) -> None:
    """Registry rows and direct probes try every validated DNS answer in order."""
    async with serving_worker() as port:
        calls: list[tuple[str, object]] = []

        def lookup(host: str, port_num: object, *_args: object, **_kwargs: object) -> list[object]:
            calls.append((host, port_num))
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port_num)) for address in answers]

        monkeypatch.setattr(socket, "getaddrinfo", lookup)
        patch_discover(monkeypatch, [registry_row(endpoint=f"worker.internal:{port}")])
        reader = ServiceHealthReader(reader_config(), timeouts=ServiceHealthReaderTimeouts(probe_seconds=0.5))
        views = await reader.read()
        direct = await reader.probe_endpoint(f"worker.internal:{port}", WORKER_TARGET)
    assert views[0].liveness == expected
    assert direct == expected
    assert calls == [("worker.internal", port), ("worker.internal", port)]


@pytest.mark.asyncio
async def test_reader_isolates_rejected_endpoint_and_returns_completed_peer(monkeypatch: pytest.MonkeyPatch) -> None:
    async with serving_worker() as port:
        patch_discover(
            monkeypatch,
            [
                registry_row(
                    endpoint="8.8.8.8:80",
                    instance="first",
                    service="forge",
                    target=ServiceHealthTarget(transport="http", health_path="/healthz"),
                ),
                registry_row(endpoint=f"127.0.0.1:{port}", instance="second", runtime_id=RUNTIME_B),
            ],
        )
        views = await ServiceHealthReader(reader_config()).read()
    assert [(view.identity.instance, view.liveness) for view in views if view.identity] == [
        ("first", "unavailable"),
        ("second", "serving"),
    ]
