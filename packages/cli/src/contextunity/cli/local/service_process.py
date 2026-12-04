"""CLI-owned subprocess runner for loopback local gRPC services."""

from __future__ import annotations

import argparse
import asyncio
import signal
from collections.abc import Awaitable
from typing import Protocol, runtime_checkable

import grpc
from contextunity.cli.local.activation import LocalServiceName, activate_local_service_config
from contextunity.core.logging import setup_logging
from contextunity.core.service_health.grpc import install_standard_health

# Shorter than the supervisor's process-group terminate grace, so the stop completes before SIGKILL.
_STOP_GRACE_SECONDS = 3.0


class _LocalServer(Protocol):
    def start(self) -> Awaitable[object]: ...

    def stop(self, grace: float | None) -> Awaitable[object]: ...


@runtime_checkable
class _GrpcServerOwner(Protocol):
    @property
    def grpc_server(self) -> object: ...


class LocalGrpcRuntime:
    """One local gRPC server coupled to its official health lifecycle.

    The CLI is the local runtime starter, so it owns the same official health
    transitions that Core ``start_grpc_server`` and ``graceful_shutdown`` own
    for normal service entrypoints: SERVING after start, NOT_SERVING before
    the graceful stop.
    """

    def __init__(self, service: LocalServiceName, server: _LocalServer) -> None:
        """Install the health service on the factory result before it starts.

        ``server`` is a ``grpc.aio`` server or a lifecycle wrapper exposing one
        as ``grpc_server``.

        Raises:
            TypeError: If no ``grpc.aio.Server`` can be reached from ``server``.
            ValueError: If ``service`` does not own a gRPC health target.
        """
        grpc_server = server.grpc_server if isinstance(server, _GrpcServerOwner) else server
        if not isinstance(grpc_server, grpc.aio.Server):
            raise TypeError(f"local {service} factory did not return a grpc.aio server")
        self._server = server
        self._health = install_standard_health(grpc_server, service=service)

    async def start(self) -> None:
        """Start the server, then report SERVING."""
        _ = await self._server.start()
        await self._health.set_serving()

    async def stop(self, grace: float | None) -> None:
        """Report NOT_SERVING to open health watchers, then stop the server with ``grace``."""
        try:
            await self._health.set_not_serving()
        finally:
            _ = await self._server.stop(grace)


async def _create_server(service: LocalServiceName) -> _LocalServer:
    activate_local_service_config(service)
    if service == "brain":
        from contextunity.brain.service.local import create_local_brain

        return await create_local_brain()
    if service == "router":
        from contextunity.router.service.local import create_local_router

        return await create_local_router()
    if service == "worker":
        from contextunity.worker.local import create_local_worker

        return await create_local_worker()
    raise ValueError(f"unsupported local gRPC service: {service}")


async def _run(service: LocalServiceName) -> None:
    """Serve one local service until SIGINT or SIGTERM, then stop it gracefully."""
    runtime = LocalGrpcRuntime(service, await _create_server(service))
    stop_requested = asyncio.Event()
    loop = asyncio.get_running_loop()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(stop_signal, stop_requested.set)
    try:
        await runtime.start()
        print(f"{service.capitalize()} gRPC listening (CLI local)")
        _ = await stop_requested.wait()
    finally:
        try:
            await runtime.stop(_STOP_GRACE_SECONDS)
        finally:
            for stop_signal in (signal.SIGINT, signal.SIGTERM):
                _ = loop.remove_signal_handler(stop_signal)


def main() -> None:
    """Run one local service selected by the parent ContextUnity CLI."""
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("brain", "router", "worker"))
    args = parser.parse_args()
    service_arg = args.service
    if service_arg == "brain":
        service: LocalServiceName = "brain"
    elif service_arg == "router":
        service = "router"
    elif service_arg == "worker":
        service = "worker"
    else:
        parser.error("service must be one of: brain, router, worker")
    setup_logging()
    try:
        asyncio.run(_run(service))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
