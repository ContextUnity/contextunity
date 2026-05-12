"""gRPC error handling decorators for ContextUnity services.

Provides ``@grpc_error_handler`` (unary) and ``@grpc_stream_error_handler``
(streaming) decorators that catch ``ContextUnityError`` and map them to
appropriate gRPC status codes via the ``ErrorRegistry``.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, overload

from .exceptions import ContextUnityError
from .logging import get_contextunit_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import grpc

logger = get_contextunit_logger(__name__)


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class _GrpcMethod(Protocol):
    """Protocol for async gRPC service methods (unary)."""

    __name__: str

    async def __call__(self, __self: object, request: object, context: object) -> object: ...


class _GrpcStreamMethod(Protocol):
    """Protocol for async generator gRPC service methods."""

    __name__: str

    def __call__(self, __self: object, request: object, context: object) -> "AsyncIterator[object]": ...


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------

#: Maps ContextUnityError codes to gRPC status codes.
#: Kept as a module-level constant; ``grpc`` is imported lazily at first use.
_ERROR_CODE_MAP: dict[str, str] = {
    "UNAUTHENTICATED": "UNAUTHENTICATED",
    "PERMISSION_DENIED": "PERMISSION_DENIED",
    "CONFIGURATION_ERROR": "FAILED_PRECONDITION",
    "SECURITY_ERROR": "PERMISSION_DENIED",
    "TAMPER_DETECTED": "ABORTED",
    "RETRIEVAL_ERROR": "NOT_FOUND",
    "PROVIDER_ERROR": "UNAVAILABLE",
    "STORAGE_ERROR": "UNAVAILABLE",
    "DB_CONNECTION_ERROR": "UNAVAILABLE",
    "CONNECTOR_ERROR": "UNAVAILABLE",
    "MODEL_ERROR": "INTERNAL",
    "INGESTION_ERROR": "INVALID_ARGUMENT",
    "TRANSFORMER_ERROR": "INVALID_ARGUMENT",
    "GRAPH_BUILDER_ERROR": "INTERNAL",
    "INTENT_ERROR": "INTERNAL",
    "LLM_EXECUTION_ERROR": "INTERNAL",
    "FEDERATED_TIMEOUT": "DEADLINE_EXCEEDED",
    "PLATFORM_SERVICE_ERROR": "UNAVAILABLE",
}


def get_grpc_status_code(error: ContextUnityError) -> grpc.StatusCode:
    """Map ContextUnityError to gRPC status code.

    Returns grpc.StatusCode value for the given error type.
    Import grpc locally to avoid hard dependency at module level.
    """
    import grpc

    status_name = _ERROR_CODE_MAP.get(error.code, "INTERNAL")
    return getattr(grpc.StatusCode, status_name)


def _classify_exception(exc: Exception) -> tuple[str, str]:
    """Classify an exception into a (grpc_status_name, message) tuple.

    For ``ContextUnityError``, uses the error code map.
    For stdlib exceptions, maps to appropriate gRPC codes.
    Returns string status names to avoid importing grpc at module level.
    """
    if isinstance(exc, ContextUnityError):
        status = _ERROR_CODE_MAP.get(exc.code, "INTERNAL")
        return status, f"[{exc.code}] {exc.message}"

    if isinstance(exc, ValueError):
        return "INVALID_ARGUMENT", str(exc) or "Validation error"
    if isinstance(exc, PermissionError):
        return "PERMISSION_DENIED", str(exc) or "Permission denied"
    return "INTERNAL", f"Unexpected {type(exc).__name__}: {exc}"


def _log_and_set_metadata(
    method_name: str,
    context: object,
    exc: Exception,
    status_code: object,
    error_message: str,
) -> None:
    """Shared logging and metadata for both unary and stream error handlers."""
    if isinstance(exc, ContextUnityError):
        logger.error(
            "%s failed: %s",
            method_name,
            error_message,
            extra={
                "error_code": exc.code,
                "error_details": exc.details,
            },
        )
        _set_metadata = getattr(context, "set_trailing_metadata", None)
        if _set_metadata is not None:
            _set_metadata([("error-code", exc.code)])
    else:
        logger.exception("%s unexpected error: %s", method_name, exc)


# ---------------------------------------------------------------------------
# Unary decorator
# ---------------------------------------------------------------------------


@overload
def grpc_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_GrpcMethod], _GrpcMethod]: ...


@overload
def grpc_error_handler(
    method: _GrpcMethod,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcMethod: ...


def grpc_error_handler(
    method: _GrpcMethod | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcMethod | Callable[[_GrpcMethod], _GrpcMethod]:
    """Decorator for unary gRPC service methods with proper error handling.

    Catches ContextUnityError and maps them to appropriate gRPC status codes.
    Also handles ``ValueError`` and ``PermissionError`` for convenience.

    Usage::

        @grpc_error_handler
        async def MyMethod(self, request, context):
            ...

        @grpc_error_handler(response_factory=my_factory)
        async def MyMethod(self, request, context):
            ...
    """
    if method is None:

        def decorator(m: _GrpcMethod) -> _GrpcMethod:
            return grpc_error_handler(method=m, response_factory=response_factory)  # type: ignore[return-value]

        return decorator

    @functools.wraps(method)
    async def wrapper(self, request, context):  # type: ignore[override]
        try:
            return await method(self, request, context)
        except asyncio.CancelledError:
            logger.info("Request %s cancelled (client disconnected or server shutting down)", method.__name__)
            raise
        except Exception as exc:
            import grpc

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(method.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                return response_factory(request, context, exc)

            await context.abort(status_code, error_message)
            raise asyncio.CancelledError(f"Aborted via {type(exc).__name__}")

    return wrapper  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Streaming decorator
# ---------------------------------------------------------------------------


@overload
def grpc_stream_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_GrpcStreamMethod], _GrpcStreamMethod]: ...


@overload
def grpc_stream_error_handler(
    method: _GrpcStreamMethod,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcStreamMethod: ...


def grpc_stream_error_handler(
    method: _GrpcStreamMethod | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcStreamMethod | Callable[[_GrpcStreamMethod], _GrpcStreamMethod]:
    """Decorator for streaming gRPC service methods with proper error handling.

    Works with async generator methods that use ``yield``.
    Catches ContextUnityError and maps them to appropriate gRPC status codes.

    Usage::

        @grpc_stream_error_handler
        async def MyStreamingMethod(self, request, context):
            yield item1
            yield item2
    """
    if method is None:

        def decorator(m: _GrpcStreamMethod) -> _GrpcStreamMethod:
            return grpc_stream_error_handler(method=m, response_factory=response_factory)  # type: ignore[return-value]

        return decorator

    @functools.wraps(method)
    async def wrapper(self, request, context):  # type: ignore[override]
        try:
            async for item in method(self, request, context):
                yield item
        except asyncio.CancelledError:
            logger.info("Stream %s cancelled (client disconnected or server shutting down)", method.__name__)
            raise
        except Exception as exc:
            import grpc

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(method.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                yield response_factory(request, context, exc)
                return

            await context.abort(status_code, error_message)
            raise asyncio.CancelledError(f"Aborted via {type(exc).__name__}")

    return wrapper  # type: ignore[return-value]
