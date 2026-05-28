"""gRPC error handling decorators for ContextUnity services.

Provides `@grpc_error_handler` (unary) and `@grpc_stream_error_handler`
(streaming) decorators that catch `ContextUnityError` and map them to
appropriate gRPC status codes via the `ErrorRegistry`.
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


class _GrpcMethod(Protocol):
    """Protocol defining the interface for unary async gRPC service methods."""

    __name__: str

    async def __call__(self, __self: object, request: object, context: object) -> object:
        """Execute the unary gRPC method.

        Args:
            __self: The gRPC service instance self reference.
            request: The incoming request protobuf message.
            context: The gRPC servicer context object.

        Returns:
            The response protobuf message.
        """
        ...


class _GrpcStreamMethod(Protocol):
    """Protocol defining the interface for streaming async gRPC service methods."""

    __name__: str

    def __call__(self, __self: object, request: object, context: object) -> AsyncIterator[object]:
        """Execute the streaming gRPC method.

        Args:
            __self: The gRPC service instance self reference.
            request: The incoming request protobuf message.
            context: The gRPC servicer context object.

        Returns:
            An async iterator yielding response protobuf messages.
        """
        ...


#: Maps ContextUnityError codes to gRPC status codes.
#: Kept as a module-level constant; ``grpc`` is imported lazily at first use.
_ERROR_CODE_MAP: dict[str, str] = {
    "UNAUTHENTICATED": "UNAUTHENTICATED",
    "PERMISSION_DENIED": "PERMISSION_DENIED",
    "CONFIGURATION_ERROR": "FAILED_PRECONDITION",
    "SHIELD_DECRYPTION_ERROR": "FAILED_PRECONDITION",
    "SECURITY_ERROR": "PERMISSION_DENIED",
    "TAMPER_DETECTED": "ABORTED",
    "RETRIEVAL_ERROR": "NOT_FOUND",
    "PROVIDER_ERROR": "UNAVAILABLE",
    "STORAGE_ERROR": "UNAVAILABLE",
    "DB_CONNECTION_ERROR": "UNAVAILABLE",
    "PLATFORM_SERVICE_ERROR": "UNAVAILABLE",
    # Service-owned exception codes (registered by services at import time)
    "ROUTER_TOOL_TIMEOUT": "DEADLINE_EXCEEDED",
    "ROUTER_LLM_ERROR": "INTERNAL",
    "ROUTER_GRAPH_BUILDER_ERROR": "INTERNAL",
    "ROUTER_INTENT_DETECTION_ERROR": "INTERNAL",
    "ROUTER_STREAM_ERROR": "INTERNAL",
    "ROUTER_PII_ERROR": "INTERNAL",
    "ROUTER_STORAGE_ERROR": "UNAVAILABLE",
    "INGESTION_ERROR": "INVALID_ARGUMENT",
    "TRANSFORMER_ERROR": "INVALID_ARGUMENT",
}

#: Prefix-based fallback for service-specific error codes.
#: When exact code is not in ``_ERROR_CODE_MAP``, the first segment
#: (e.g. ``ROUTER`` from ``ROUTER_LLM_ERROR``) is checked here.
#: This allows services to define their own codes without touching core.
_SERVICE_PREFIX_MAP: dict[str, str] = {
    "ROUTER": "INTERNAL",
    "BRAIN": "INTERNAL",
    "SHIELD": "FAILED_PRECONDITION",
    "COMMERCE": "INTERNAL",
    "WORKSHOP": "INTERNAL",
    "WORKER": "INTERNAL",
}


def _resolve_status_name(code: str) -> str:
    """Resolve a ContextUnityError code to a gRPC status name.

    Tries exact match first, then falls back to service prefix matching.

    Args:
        code: The error code string (e.g. ``"ROUTER_LLM_ERROR"``).

    Returns:
        A gRPC StatusCode name string (e.g. ``"INTERNAL"``).
    """
    exact = _ERROR_CODE_MAP.get(code)
    if exact is not None:
        return exact
    prefix = code.split("_", 1)[0]
    return _SERVICE_PREFIX_MAP.get(prefix, "INTERNAL")


def get_grpc_status_code(error: ContextUnityError) -> grpc.StatusCode:
    """Map a ContextUnityError to its corresponding gRPC StatusCode.

    Uses exact code match first, then falls back to service prefix mapping.

    Args:
        error: The ContextUnityError to extract the code from.

    Returns:
        grpc.StatusCode: The matched gRPC StatusCode instance. Defaults to grpc.StatusCode.INTERNAL.
    """
    import grpc

    status_name = _resolve_status_name(error.code)
    return getattr(grpc.StatusCode, status_name)


def _classify_exception(exc: Exception) -> tuple[str, str]:
    """Classify an exception into a (gRPC status name, message) tuple.

    Handles ContextUnityError instances, ValueError, PermissionError, and generic Python exceptions.

    Args:
        exc: The raised exception instance.

    Returns:
        tuple[str, str]: A tuple of (gRPC status name string, serialized error message).
    """
    if isinstance(exc, ContextUnityError):
        status = _resolve_status_name(exc.code)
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
    """Log the exception details and attach error codes to the gRPC trailing metadata.

    Allows downstream gRPC clients (like the ContextUnity SDK client) to extract
    the original platform-specific error code without parsing the message string.

    Args:
        method_name: Name of the gRPC method where the error occurred.
        context: The active gRPC servicer context.
        exc: The raised exception.
        status_code: The mapped gRPC StatusCode.
        error_message: The formatted error message.
    """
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


@overload
def grpc_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_GrpcMethod], _GrpcMethod]:
    """Overload for decorator usage without arguments (e.g. `@grpc_error_handler`)."""
    ...


@overload
def grpc_error_handler(
    method: _GrpcMethod,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcMethod:
    """Overload for decorator usage with arguments (e.g. `@grpc_error_handler(...)`)."""
    ...


def grpc_error_handler(
    method: _GrpcMethod | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcMethod | Callable[[_GrpcMethod], _GrpcMethod]:
    """Decorator for unary gRPC service methods to handle exceptions cleanly.

    Catches raised exceptions, maps them to standard gRPC statuses, sets trailing metadata
    headers with ContextUnity-specific error codes, and aborts the RPC context.

    If a `response_factory` is provided, instead of aborting the context, it sets the status
    code and returns a fallback response object generated by the factory.

    Args:
        method: The async unary gRPC servicer method to wrap.
        response_factory: Optional factory callable to return a custom fallback response.

    Returns:
        _GrpcMethod | Callable[[_GrpcMethod], _GrpcMethod]: The wrapped gRPC servicer method or a decorator function.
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

            if isinstance(exc, grpc.RpcError):
                raise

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


@overload
def grpc_stream_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_GrpcStreamMethod], _GrpcStreamMethod]:
    """Overload for decorator usage without arguments on streaming endpoints."""
    ...


@overload
def grpc_stream_error_handler(
    method: _GrpcStreamMethod,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcStreamMethod:
    """Overload for decorator usage with arguments on streaming endpoints."""
    ...


def grpc_stream_error_handler(
    method: _GrpcStreamMethod | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcStreamMethod | Callable[[_GrpcStreamMethod], _GrpcStreamMethod]:
    """Decorator for streaming gRPC service methods to handle exceptions cleanly.

    Similar to `@grpc_error_handler`, but wraps async generators and yields values.

    Args:
        method: The async streaming gRPC servicer method to wrap.
        response_factory: Optional factory callable to yield a fallback response item.

    Returns:
        _GrpcStreamMethod | Callable[[_GrpcStreamMethod], _GrpcStreamMethod]: The wrapped streaming gRPC method or a decorator function.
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

            if isinstance(exc, grpc.RpcError):
                raise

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


# ---- Synchronous gRPC Error Handler (for Zero and other sync services) ------


class _GrpcSyncMethod(Protocol):
    """Protocol defining the interface for synchronous unary gRPC service methods."""

    __name__: str

    def __call__(self, __self: object, request: object, context: object) -> object:
        """Execute the synchronous unary gRPC method.

        Args:
            __self: The gRPC service instance self reference.
            request: The incoming request protobuf message.
            context: The gRPC servicer context object.

        Returns:
            The response protobuf message.
        """
        ...


@overload
def grpc_sync_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_GrpcSyncMethod], _GrpcSyncMethod]:
    """Overload for decorator usage without arguments."""
    ...


@overload
def grpc_sync_error_handler(
    method: _GrpcSyncMethod,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcSyncMethod:
    """Overload for decorator usage with arguments."""
    ...


def grpc_sync_error_handler(
    method: _GrpcSyncMethod | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _GrpcSyncMethod | Callable[[_GrpcSyncMethod], _GrpcSyncMethod]:
    """Decorator for synchronous unary gRPC service methods to handle exceptions cleanly.

    Identical to ``@grpc_error_handler`` but for non-async servicers (e.g. Zero).
    Catches raised exceptions, maps them to standard gRPC statuses, and aborts the context.

    Args:
        method: The synchronous unary gRPC servicer method to wrap.
        response_factory: Optional factory callable to return a custom fallback response.

    Returns:
        The wrapped synchronous gRPC servicer method or a decorator function.
    """
    if method is None:

        def decorator(m: _GrpcSyncMethod) -> _GrpcSyncMethod:
            return grpc_sync_error_handler(method=m, response_factory=response_factory)  # type: ignore[return-value]

        return decorator

    @functools.wraps(method)
    def wrapper(self, request, context):  # type: ignore[override]
        try:
            return method(self, request, context)
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(method.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                return response_factory(request, context, exc)

            context.set_code(status_code)
            context.set_details(error_message)
            return None

    return wrapper  # type: ignore[return-value]
