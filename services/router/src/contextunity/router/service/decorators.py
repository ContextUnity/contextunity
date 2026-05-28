"""gRPC error handling decorators for contextunity.router dispatcher service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.grpc_errors import (
    GrpcHandler,
    GrpcStreamHandler,
)
from contextunity.core.grpc_errors import (
    grpc_error_handler as core_unary_handler,
)
from contextunity.core.grpc_errors import (
    grpc_stream_error_handler as core_stream_handler,
)

from contextunity.router.service.helpers import router_error_response_factory

if TYPE_CHECKING:
    pass


def grpc_error_handler(method: GrpcHandler) -> GrpcHandler:
    """Wrap a unary gRPC method with the router's error response factory."""
    return core_unary_handler(method, response_factory=router_error_response_factory)


def grpc_stream_error_handler(method: GrpcStreamHandler) -> GrpcStreamHandler:
    """Wrap a streaming gRPC method with the router's error response factory."""
    return core_stream_handler(method, response_factory=router_error_response_factory)


__all__ = ["grpc_error_handler", "grpc_stream_error_handler"]
