"""Security error redaction at shared gRPC decorator boundaries."""

from __future__ import annotations

import asyncio

import grpc
import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import (
    grpc_error_handler,
    grpc_stream_error_handler,
    grpc_sync_error_handler,
)


class _AioShapedContext:
    """Minimal grpc.aio-compatible context used by the shared decorator."""

    def __init__(self) -> None:
        self.code: grpc.StatusCode | None = None
        self.details: str | None = None
        self.trailing: tuple[tuple[str, str], ...] = ()

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        self.trailing = metadata

    async def abort(self, code: grpc.StatusCode, details: str) -> None:
        self.code = code
        self.details = details
        raise asyncio.CancelledError("aborted")

    def set_code(self, code: grpc.StatusCode) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


async def _failing_security_stream(
    _service: object,
    request: object,
    context: _AioShapedContext,
):
    """Raise a security failure when the production streaming wrapper iterates."""
    if request is None:
        yield context
    raise SecurityError("security failure")


def _failing_sync_security_rpc(
    _service: object,
    _request: object,
    _context: _AioShapedContext,
) -> object:
    """Raise a security failure at the synchronous servicer seam."""
    raise SecurityError("security failure")


async def _failing_security_rpc(_service: object, _request: object, context: _AioShapedContext) -> object:
    """Raise a sensitive authorization failure at the shared Worker-compatible seam."""
    raise SecurityError("tenant=acme secret=not-for-client")


@pytest.mark.asyncio
async def test_grpc_error_handler_redacts_security_error_detail() -> None:
    """Security failures preserve code and status while hiding sensitive diagnostics."""
    handled_rpc = grpc_error_handler(_failing_security_rpc)
    context = _AioShapedContext()

    with pytest.raises(asyncio.CancelledError, match="aborted"):
        await handled_rpc(object(), object(), context)

    assert context.code == grpc.StatusCode.PERMISSION_DENIED
    assert context.details == "[SECURITY_ERROR] Security request denied"
    assert context.trailing == (("error-code", "SECURITY_ERROR"),)


@pytest.mark.asyncio
async def test_grpc_stream_error_handler_redacts_security_error_detail() -> None:
    """The streaming wrapper has the same client-safe failure contract."""
    handled_stream = grpc_stream_error_handler(_failing_security_stream)
    context = _AioShapedContext()

    with pytest.raises(asyncio.CancelledError, match="aborted"):
        await anext(handled_stream(object(), object(), context))

    assert context.code == grpc.StatusCode.PERMISSION_DENIED
    assert context.details == "[SECURITY_ERROR] Security request denied"
    assert context.trailing == (("error-code", "SECURITY_ERROR"),)


def test_grpc_sync_error_handler_redacts_security_error_detail() -> None:
    """The synchronous wrapper has the same client-safe failure contract."""
    handled_rpc = grpc_sync_error_handler(_failing_sync_security_rpc)
    context = _AioShapedContext()

    assert handled_rpc(object(), object(), context) is None
    assert context.code == grpc.StatusCode.PERMISSION_DENIED
    assert context.details == "[SECURITY_ERROR] Security request denied"
    assert context.trailing == (("error-code", "SECURITY_ERROR"),)
