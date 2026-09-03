"""Compiler exceptions through the public gRPC error-handler metadata seam."""

from __future__ import annotations

from typing import Protocol, TypedDict, runtime_checkable

import grpc
import grpc.aio
import pytest
from contextunity.core.exceptions import ContextUnityError, PlatformServiceError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.router.core.exceptions import RouterLLMError, RouterToolTimeout

_FAIL_METHOD = "/test.Fail/Fail"


class _CompilerDetails(TypedDict, total=False):
    model: str
    node_name: str
    tool_binding: str
    timeout_seconds: int
    service: str


def _identity_bytes(value: bytes) -> bytes:
    return value


class _FailingServicer:
    def __init__(self, exc: ContextUnityError) -> None:
        self.raised = exc

    @grpc_error_handler
    async def Fail(self, _request: object, _context: object) -> bytes:
        raise self.raised


class _FailingHandler(grpc.GenericRpcHandler):
    def __init__(self, servicer: _FailingServicer) -> None:
        self.owned_servicer = servicer

    def service(self, handler_call_details: grpc.HandlerCallDetails) -> grpc.RpcMethodHandler[bytes, bytes] | None:
        if handler_call_details.method != _FAIL_METHOD:
            return None

        async def fail(request: bytes, context: grpc.aio.ServicerContext[bytes, bytes]) -> bytes:
            return await self.owned_servicer.Fail(request, context)

        return grpc.unary_unary_rpc_method_handler(
            fail,
            request_deserializer=_identity_bytes,
            response_serializer=_identity_bytes,
        )


@runtime_checkable
class _TrailingMetadata(Protocol):
    def get(self, key: str) -> object: ...


def _as_text(value: object) -> str | None:
    if isinstance(value, bytes):
        return value.decode()
    if isinstance(value, str):
        return value
    return None


def _trailing_error_code(rpc_error: grpc.RpcError) -> str:
    trailing: object = rpc_error.trailing_metadata()
    if not isinstance(trailing, _TrailingMetadata):
        raise AssertionError(f"trailing metadata has no get(): {trailing!r}")
    text = _as_text(trailing.get("error-code"))
    if text is None:
        raise AssertionError(f"missing error-code in trailing metadata: {trailing!r}")
    return text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc_cls", "code", "grpc_status", "detail_kwargs"),
    [
        (
            RouterLLMError,
            "ROUTER_LLM_ERROR",
            grpc.StatusCode.INTERNAL,
            {"model": "gpt-5-mini", "node_name": "classifier"},
        ),
        (
            RouterToolTimeout,
            "ROUTER_TOOL_TIMEOUT",
            grpc.StatusCode.DEADLINE_EXCEEDED,
            {"tool_binding": "export_products", "timeout_seconds": 60},
        ),
        (
            PlatformServiceError,
            "PLATFORM_SERVICE_ERROR",
            grpc.StatusCode.UNAVAILABLE,
            {"service": "brain", "tool_binding": "brain_search"},
        ),
    ],
    ids=["RouterLLMError", "RouterToolTimeout", "PlatformServiceError"],
)
async def test_maps_to_grpc_status_over_transport(
    unused_tcp_port: int,
    exc_cls: type[ContextUnityError],
    code: str,
    grpc_status: grpc.StatusCode,
    detail_kwargs: _CompilerDetails,
) -> None:
    err = exc_cls(message="fail", **detail_kwargs)
    server = grpc.aio.server()
    server.add_generic_rpc_handlers((_FailingHandler(_FailingServicer(err)),))
    endpoint = f"127.0.0.1:{unused_tcp_port}"
    _ = server.add_insecure_port(endpoint)
    await server.start()
    channel = grpc.aio.insecure_channel(endpoint)
    call = channel.unary_unary(
        _FAIL_METHOD,
        request_serializer=_identity_bytes,
        response_deserializer=_identity_bytes,
    )
    try:
        with pytest.raises(grpc.RpcError) as caught:
            await call(b"x", timeout=3)
        rpc_error = caught.value
        assert rpc_error.code() == grpc_status
        assert _trailing_error_code(rpc_error) == code
        assert rpc_error.details() == f"[{code}] fail"
    finally:
        await channel.close()
        await server.stop(grace=0)


pytestmark = [pytest.mark.integration, pytest.mark.inproc]
