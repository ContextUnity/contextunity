"""Request-policy utilities for gRPC permission interceptors.

This module owns the policy boundary that classifies public methods, evaluates
verified-token permissions, and constructs a protocol-correct denial handler.
The interceptor itself retains verification, revocation, and auth-context
lifecycle authority.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import TypeVar

import grpc
from contextunity.core.logging import ContextUnitLoggerAdapter
from contextunity.core.types import GrpcServicerContext

from ..tokens import ContextToken

_RequestT = TypeVar("_RequestT")
_ResponseT = TypeVar("_ResponseT")

# Exact official methods that bypass token permission checks.
_PUBLIC_METHODS = frozenset(
    {
        "/grpc.health.v1.Health/Check",
        "/grpc.health.v1.Health/Watch",
        "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
        "/grpc.reflection.v1alpha.ServerReflection/ServerReflectionInfo",
    }
)


def mask_token_id(token_id: str | None) -> str:
    """Mask a token id for logs/errors without exposing its full value."""
    if not token_id:
        return "<none>"
    tid = token_id.strip()
    if not tid:
        return "<none>"
    if len(tid) <= 12:
        return tid
    return f"{tid[:4]}…{tid[-4:]}"


def extract_rpc_name(full_method: str) -> str:
    """Extract the RPC name from a fully-qualified method string."""
    return full_method.rsplit("/", 1)[-1] if "/" in full_method else full_method


def should_skip(method: str) -> bool:
    """Return whether an exact public gRPC method bypasses permission checks."""
    return method in _PUBLIC_METHODS


def check_permission(
    token: ContextToken,
    required: str,
    *,
    tenant_id: str | None = None,
) -> str | None:
    """Return a denial reason unless the token has permission and tenant access."""
    if not token.has_permission(required):
        return f"missing permission: {required}"

    if tenant_id and hasattr(token, "can_access_tenant"):
        if not token.can_access_tenant(tenant_id):
            return f"tenant access denied: {tenant_id}"

    return None


async def build_denial_handler(
    *,
    logger: ContextUnitLoggerAdapter,
    service_name: str,
    rpc_name: str,
    deny_reason: str,
    deny_code: grpc.StatusCode,
    continuation: Callable[
        [grpc.HandlerCallDetails],
        Awaitable[grpc.RpcMethodHandler[_RequestT, _ResponseT] | None],
    ],
    handler_call_details: grpc.HandlerCallDetails,
) -> grpc.RpcMethodHandler[_RequestT, _ResponseT]:
    """Construct the denial handler matching the intercepted RPC stream shape."""
    logger.warning(
        "%s DENIED '%s' — %s",
        service_name,
        rpc_name,
        deny_reason,
    )

    deny_message = f"{service_name}: {rpc_name} denied — {deny_reason}"

    async def denied_unary_unary(_request: object, context: GrpcServicerContext) -> None:
        await context.abort(deny_code, deny_message)

    async def denied_unary_stream(
        _request: object,
        context: GrpcServicerContext,
    ) -> AsyncIterator[object]:
        await context.abort(deny_code, deny_message)
        for _ in ():
            yield _

    async def denied_stream_unary(
        _request_iterator: AsyncIterator[object],
        context: GrpcServicerContext,
    ) -> None:
        await context.abort(deny_code, deny_message)

    async def denied_stream_stream(
        _request_iterator: AsyncIterator[object],
        context: GrpcServicerContext,
    ) -> AsyncIterator[object]:
        await context.abort(deny_code, deny_message)
        for _ in ():
            yield _

    handler = await continuation(handler_call_details)
    if not handler:
        return grpc.unary_unary_rpc_method_handler(denied_unary_unary)

    request_streaming = getattr(handler, "request_streaming", False)
    response_streaming = getattr(handler, "response_streaming", False)

    if request_streaming and response_streaming:
        return grpc.stream_stream_rpc_method_handler(denied_stream_stream)
    if request_streaming:
        return grpc.stream_unary_rpc_method_handler(denied_stream_unary)
    if response_streaming:
        return grpc.unary_stream_rpc_method_handler(denied_unary_stream)
    return grpc.unary_unary_rpc_method_handler(denied_unary_unary)
