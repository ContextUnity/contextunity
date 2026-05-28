"""gRPC error handling decorators for ContextUnity services.

Provides ``@grpc_error_handler`` (async unary), ``@grpc_stream_error_handler``
(async streaming), and ``@grpc_sync_error_handler`` (synchronous unary)
decorators that catch ``ContextUnityError`` and map them to appropriate gRPC
status codes via the ``ErrorRegistry``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import TYPE_CHECKING, Any, TypeAlias, TypeVar, overload

from .exceptions import ContextUnityError
from .logging import get_contextunit_logger

if TYPE_CHECKING:
    import grpc

logger = get_contextunit_logger(__name__)

# ---------------------------------------------------------------------------
# Concrete handler signatures used by gRPC servicers.
# ---------------------------------------------------------------------------

#: Async unary: ``async def Method(self, request, context) -> response``
GrpcHandler: TypeAlias = Callable[..., Coroutine[Any, Any, Any]]
#: Async stream: ``async def Method(self, request, context) -> AsyncIterator``
GrpcStreamHandler: TypeAlias = Callable[..., AsyncIterator[Any]]
#: Sync unary: ``def Method(self, request, context) -> response``
GrpcSyncHandler: TypeAlias = Callable[..., Any]

_F = TypeVar("_F", bound=Callable[..., Any])

# ---------------------------------------------------------------------------
# Error-code → gRPC-status mapping
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Async unary decorator
# ---------------------------------------------------------------------------


@overload
def grpc_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_F], _F]: ...


@overload
def grpc_error_handler(
    method: _F,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _F: ...


def grpc_error_handler(
    method: _F | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Any:
    """Decorator for unary gRPC service methods to handle exceptions cleanly.

    Catches raised exceptions, maps them to standard gRPC statuses, sets trailing metadata
    headers with ContextUnity-specific error codes, and aborts the RPC context.

    If a ``response_factory`` is provided, instead of aborting the context, it sets the status
    code and returns a fallback response object generated by the factory.

    Can be used bare (``@grpc_error_handler``) or with keyword arguments
    (``@grpc_error_handler(response_factory=...)``)::

        @grpc_error_handler
        async def MyRpc(self, request, context): ...

    Args:
        method: The async unary gRPC servicer method to wrap.
        response_factory: Optional factory callable to return a custom fallback response.

    Returns:
        The wrapped gRPC servicer method or a decorator function.
    """
    if method is None:
        return lambda m: grpc_error_handler(m, response_factory=response_factory)

    original = method  # capture for the closure so _F is not narrowed

    async def _wrapper(self: Any, request: Any, context: Any) -> Any:
        try:
            return await original(self, request, context)
        except asyncio.CancelledError:
            logger.info("Request %s cancelled (client disconnected or server shutting down)", original.__name__)
            raise
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(original.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                return response_factory(request, context, exc)

            await context.abort(status_code, error_message)
            raise asyncio.CancelledError(f"Aborted via {type(exc).__name__}")

    _wrapper.__name__ = original.__name__
    _wrapper.__qualname__ = original.__qualname__
    _wrapper.__doc__ = original.__doc__
    _wrapper.__module__ = original.__module__
    setattr(_wrapper, "__wrapped__", original)
    return _wrapper


# ---------------------------------------------------------------------------
# Async streaming decorator
# ---------------------------------------------------------------------------


@overload
def grpc_stream_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_F], _F]: ...


@overload
def grpc_stream_error_handler(
    method: _F,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _F: ...


def grpc_stream_error_handler(
    method: _F | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Any:
    """Decorator for streaming gRPC service methods to handle exceptions cleanly.

    Similar to ``@grpc_error_handler``, but wraps async generators and yields values.

    Args:
        method: The async streaming gRPC servicer method to wrap.
        response_factory: Optional factory callable to yield a fallback response item.

    Returns:
        The wrapped streaming gRPC method or a decorator function.
    """
    if method is None:
        return lambda m: grpc_stream_error_handler(m, response_factory=response_factory)

    original = method

    async def _wrapper(self: Any, request: Any, context: Any) -> AsyncIterator[Any]:
        try:
            async for item in original(self, request, context):
                yield item
        except asyncio.CancelledError:
            logger.info("Stream %s cancelled (client disconnected or server shutting down)", original.__name__)
            raise
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(original.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                yield response_factory(request, context, exc)
                return

            await context.abort(status_code, error_message)
            raise asyncio.CancelledError(f"Aborted via {type(exc).__name__}")

    _wrapper.__name__ = original.__name__
    _wrapper.__qualname__ = original.__qualname__
    _wrapper.__doc__ = original.__doc__
    _wrapper.__module__ = original.__module__
    setattr(_wrapper, "__wrapped__", original)
    return _wrapper


# ---------------------------------------------------------------------------
# Synchronous unary decorator
# ---------------------------------------------------------------------------


@overload
def grpc_sync_error_handler(
    method: None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Callable[[_F], _F]: ...


@overload
def grpc_sync_error_handler(
    method: _F,
    *,
    response_factory: Callable[..., object] | None = None,
) -> _F: ...


def grpc_sync_error_handler(
    method: _F | None = None,
    *,
    response_factory: Callable[..., object] | None = None,
) -> Any:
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
        return lambda m: grpc_sync_error_handler(m, response_factory=response_factory)

    original = method

    def _wrapper(self: Any, request: Any, context: Any) -> Any:
        try:
            return original(self, request, context)
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = _classify_exception(exc)
            status_code = getattr(grpc.StatusCode, status_name)
            _log_and_set_metadata(original.__name__, context, exc, status_code, error_message)

            if response_factory:
                context.set_code(status_code)
                context.set_details(error_message)
                return response_factory(request, context, exc)

            context.set_code(status_code)
            context.set_details(error_message)
            return None

    _wrapper.__name__ = original.__name__
    _wrapper.__qualname__ = original.__qualname__
    _wrapper.__doc__ = original.__doc__
    _wrapper.__module__ = original.__module__
    setattr(_wrapper, "__wrapped__", original)
    return _wrapper
