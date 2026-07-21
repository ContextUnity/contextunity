"""CLI-owned subprocess runner for loopback local gRPC services."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable
from typing import Protocol

from contextunity.cli.local.activation import LocalServiceName, activate_local_service_config
from contextunity.core.logging import setup_logging


class _LocalServer(Protocol):
    def start(self) -> Awaitable[object]: ...

    def wait_for_termination(self, timeout: float | None = None) -> Awaitable[object]: ...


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
    server = await _create_server(service)
    _ = await server.start()
    print(f"{service.capitalize()} gRPC listening (CLI local)")
    _ = await server.wait_for_termination()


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
