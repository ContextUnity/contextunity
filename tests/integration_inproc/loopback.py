"""Loopback gRPC transport for in-process tests that serve their own handlers."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager

import grpc


def build_server(
    *,
    interceptors: Sequence[grpc.aio.ServerInterceptor] = (),
    options: Sequence[tuple[str, str | int]] | None = None,
) -> grpc.aio.Server:
    """Construct an unstarted server for a test that drives port binding and start itself."""
    return grpc.aio.server(interceptors=interceptors, options=options)


@asynccontextmanager
async def serve_loopback(
    register: Callable[[grpc.aio.Server], None],
    *,
    interceptors: Sequence[grpc.aio.ServerInterceptor] = (),
    options: Sequence[tuple[str, str | int]] | None = None,
    credentials: grpc.ServerCredentials | None = None,
    endpoint: str = "127.0.0.1:0",
) -> AsyncGenerator[str]:
    """Serve what ``register`` adds on ``endpoint`` and yield its bound address.

    Bind errors propagate. Exit stops the server, including one the test already stopped.
    """
    server = build_server(interceptors=interceptors, options=options)
    try:
        register(server)
        port = (
            server.add_insecure_port(endpoint) if credentials is None else server.add_secure_port(endpoint, credentials)
        )
        await server.start()
        yield f"{endpoint.rsplit(':', 1)[0]}:{port}"
    finally:
        await server.stop(0)


@asynccontextmanager
async def open_channel(address: str) -> AsyncGenerator[grpc.aio.Channel]:
    """Yield a plaintext client channel to ``address`` and close it on exit."""
    channel = grpc.aio.insecure_channel(address)
    try:
        yield channel
    finally:
        await channel.close()


__all__ = ["build_server", "open_channel", "serve_loopback"]
