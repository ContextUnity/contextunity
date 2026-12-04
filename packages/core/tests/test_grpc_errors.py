"""Tests for gRPC error-handler context extraction (grpc.aio compatibility)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine

import grpc
import pytest
from contextunity.core.exceptions import ConfigurationError, ContextUnityError
from contextunity.core.grpc_errors import (
    get_grpc_status_code,
    grpc_error_handler,
)
from contextunity.core.types import GrpcServicerContext

pytestmark = pytest.mark.unit


class _AioShapedContext:
    """Minimal context matching ``grpc.aio.ServicerContext`` surface used by core."""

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


async def failing_rpc(_service: object, _request: object, context: _AioShapedContext) -> object:
    """Raise the typed configuration failure at the unary-servicer seam."""
    raise ConfigurationError("registration failed for test")


async def failing_shield_rpc(_service: object, _request: object, context: _AioShapedContext) -> object:
    """Raise an unlisted Shield code through the unary-servicer seam."""
    raise ContextUnityError("Shield failure for test", code="SHIELD_UNLISTED_FAILURE")


async def failing_unlisted_rpc(_service: object, _request: object, context: _AioShapedContext) -> object:
    """Raise a code without a registered service prefix through the unary-servicer seam."""
    raise ContextUnityError("Generic failure for test", code="UNLISTED_FAILURE")


def test_grpc_servicer_context_protocol_matches_aio_shape() -> None:
    """``grpc.aio.ServicerContext`` lacks ``get_trailing_metadata``; protocol must not require it."""
    assert not hasattr(grpc.aio.ServicerContext, "get_trailing_metadata")
    assert isinstance(_AioShapedContext(), GrpcServicerContext)


@pytest.mark.parametrize(
    ("error_code", "status"),
    [
        ("BRAIN_OPERATION_CONFLICT", grpc.StatusCode.ABORTED),
        ("BRAIN_STALE_SOURCE_REVISION", grpc.StatusCode.ABORTED),
        ("BRAIN_SOURCE_LIFECYCLE_STATE_ERROR", grpc.StatusCode.FAILED_PRECONDITION),
        ("BRAIN_SYNAPSES_DISABLED", grpc.StatusCode.FAILED_PRECONDITION),
        ("BRAIN_UDB_DISABLED", grpc.StatusCode.FAILED_PRECONDITION),
        ("WORKER_VALIDATION_ERROR", grpc.StatusCode.INVALID_ARGUMENT),
        ("WORKER_SCHEDULE_BUSY", grpc.StatusCode.ABORTED),
    ],
)
def test_cell_source_lifecycle_faults_have_expected_grpc_statuses(
    error_code: str,
    status: grpc.StatusCode,
) -> None:
    """Normal replay/CAS/lifecycle outcomes are not reported as INTERNAL."""
    assert get_grpc_status_code(ContextUnityError(code=error_code)) is status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error_code", "message", "status"),
    [
        ("UNAVAILABLE", "Project-bound service unavailable", grpc.StatusCode.UNAVAILABLE),
        ("FAILED_PRECONDITION", "Run is disabled", grpc.StatusCode.FAILED_PRECONDITION),
    ],
)
async def test_grpc_error_handler_preserves_raw_grpc_status_codes(
    error_code: str,
    message: str,
    status: grpc.StatusCode,
) -> None:
    """Raw standard status codes retain their status, safe detail, and typed metadata."""

    async def failing_rpc(_service: object, _request: object, _context: _AioShapedContext) -> object:
        raise ContextUnityError(message=message, code=error_code)

    handled_rpc = grpc_error_handler(failing_rpc)
    ctx = _AioShapedContext()

    with pytest.raises(asyncio.CancelledError, match="aborted"):
        await handled_rpc(object(), object(), ctx)

    assert ctx.code is status
    assert ctx.details == f"[{error_code}] {message}"
    assert ctx.trailing == (("error-code", error_code),)


@pytest.mark.asyncio
async def test_grpc_error_handler_preserves_configuration_error_contract() -> None:
    """The public unary decorator preserves typed code, detail, and metadata."""

    handled_rpc = grpc_error_handler(failing_rpc)
    ctx = _AioShapedContext()
    with pytest.raises(asyncio.CancelledError, match="aborted"):
        await handled_rpc(object(), object(), ctx)
    assert ctx.code == grpc.StatusCode.FAILED_PRECONDITION
    assert ctx.details == "[CONFIGURATION_ERROR] registration failed for test"
    assert ctx.trailing == (("error-code", "CONFIGURATION_ERROR"),)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rpc", "error_code", "message", "status"),
    [
        (failing_shield_rpc, "SHIELD_UNLISTED_FAILURE", "Shield failure for test", grpc.StatusCode.FAILED_PRECONDITION),
        (failing_unlisted_rpc, "UNLISTED_FAILURE", "Generic failure for test", grpc.StatusCode.INTERNAL),
    ],
    ids=("shield-prefix", "generic-fallback"),
)
async def test_grpc_error_handler_distinguishes_shield_prefix_from_generic_fallback(
    rpc: Callable[[object, object, _AioShapedContext], Coroutine[object, object, object]],
    error_code: str,
    message: str,
    status: grpc.StatusCode,
) -> None:
    """Unlisted Shield codes are distinct from the generic INTERNAL fallback."""
    handled_rpc = grpc_error_handler(rpc)
    ctx = _AioShapedContext()

    with pytest.raises(asyncio.CancelledError, match="aborted"):
        await handled_rpc(object(), object(), ctx)

    assert ctx.code is status
    assert ctx.details == f"[{error_code}] {message}"
    assert ctx.trailing == (("error-code", error_code),)
