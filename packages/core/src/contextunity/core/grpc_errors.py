"""Public gRPC error-handling decorators and status mapping.

Classification and RPC metadata live in ``grpc_error_classification`` while
the protocol-specific wrappers live in ``grpc_error_decorators``.
"""

from .grpc_error_classification import get_grpc_status_code
from .grpc_error_decorators import (
    grpc_error_handler,
    grpc_stream_error_handler,
    grpc_sync_error_handler,
)

__all__ = [
    "get_grpc_status_code",
    "grpc_error_handler",
    "grpc_stream_error_handler",
    "grpc_sync_error_handler",
]
