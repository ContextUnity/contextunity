"""Loopback gRPC transport for in-process tests that serve their own handlers."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager

import grpc


@asynccontextmanager
async def serve_loopback(
    register: Callable[[grpc.aio.Server], None],
    *,
    interceptors: Sequence[grpc.aio.ServerInterceptor] = (),
    options: Sequence[tuple[str, str | int]] | None = None,
    credentials: grpc.ServerCredentials | None = None,
) -> AsyncGenerator[str]:
    """Serve what ``register`` adds on an ephemeral 127.0.0.1 port and yield its address."""
    server = grpc.aio.server(interceptors=interceptors, options=options)
    try:
        register(server)
        port = (
            server.add_insecure_port("127.0.0.1:0")
            if credentials is None
            else server.add_secure_port("127.0.0.1:0", credentials)
        )
        await server.start()
        yield f"127.0.0.1:{port}"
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


__all__ = ["open_channel", "serve_loopback"]
