"""Protocol-specific gRPC exception wrappers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import ParamSpec, TypeVar, overload

from .grpc_error_classification import (
    classify_exception,
    extract_request_context,
    log_and_set_metadata,
    logger,
    status_code_from_name,
)
from .types import GrpcStreamErrorResponseFactory, GrpcUnaryErrorResponseFactory

P = ParamSpec("P")
R = TypeVar("R")
StreamItem = TypeVar("StreamItem")


@overload
def grpc_error_handler(
    method: None = None,
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> Callable[[Callable[P, Coroutine[object, object, R]]], Callable[P, Coroutine[object, object, R]]]: ...


@overload
def grpc_error_handler(
    method: Callable[P, Coroutine[object, object, R]],
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> Callable[P, Coroutine[object, object, R]]: ...


def grpc_error_handler(
    method: Callable[P, Coroutine[object, object, R]] | None = None,
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> (
    Callable[[Callable[P, Coroutine[object, object, R]]], Callable[P, Coroutine[object, object, R]]]
    | Callable[P, Coroutine[object, object, R]]
):
    """Wrap an async unary gRPC service method with typed error handling."""
    if method is None:
        return lambda wrapped: grpc_error_handler(wrapped, response_factory=response_factory)

    original = method

    async def _wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await original(*args, **kwargs)
        except asyncio.CancelledError:
            logger.info(
                "Request %s cancelled (client disconnected or server shutting down)",
                original.__name__,
            )
            raise
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = classify_exception(exc)
            status_code = status_code_from_name(status_name)
            request, context = extract_request_context(args)
            log_and_set_metadata(original.__name__, context, exc, error_message)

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


@overload
def grpc_stream_error_handler(
    method: None = None,
    *,
    response_factory: GrpcStreamErrorResponseFactory[StreamItem] | None = None,
) -> Callable[[Callable[P, AsyncIterator[StreamItem]]], Callable[P, AsyncIterator[StreamItem]]]: ...


@overload
def grpc_stream_error_handler(
    method: Callable[P, AsyncIterator[StreamItem]],
    *,
    response_factory: GrpcStreamErrorResponseFactory[StreamItem] | None = None,
) -> Callable[P, AsyncIterator[StreamItem]]: ...


def grpc_stream_error_handler(
    method: Callable[P, AsyncIterator[StreamItem]] | None = None,
    *,
    response_factory: GrpcStreamErrorResponseFactory[StreamItem] | None = None,
) -> (
    Callable[[Callable[P, AsyncIterator[StreamItem]]], Callable[P, AsyncIterator[StreamItem]]]
    | Callable[P, AsyncIterator[StreamItem]]
):
    """Wrap an async streaming gRPC service method with typed error handling."""
    if method is None:
        return lambda wrapped: grpc_stream_error_handler(wrapped, response_factory=response_factory)

    original = method

    async def _wrapper(*args: P.args, **kwargs: P.kwargs) -> AsyncIterator[StreamItem]:
        try:
            async for item in original(*args, **kwargs):
                yield item
        except asyncio.CancelledError:
            logger.info(
                "Stream %s cancelled (client disconnected or server shutting down)",
                original.__name__,
            )
            raise
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = classify_exception(exc)
            status_code = status_code_from_name(status_name)
            request, context = extract_request_context(args)
            log_and_set_metadata(original.__name__, context, exc, error_message)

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


@overload
def grpc_sync_error_handler(
    method: None = None,
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R | None]]: ...


@overload
def grpc_sync_error_handler(
    method: Callable[P, R],
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> Callable[P, R | None]: ...


def grpc_sync_error_handler(
    method: Callable[P, R] | None = None,
    *,
    response_factory: GrpcUnaryErrorResponseFactory[R] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R | None]] | Callable[P, R | None]:
    """Wrap a synchronous unary gRPC service method with typed error handling."""
    if method is None:
        return lambda wrapped: grpc_sync_error_handler(wrapped, response_factory=response_factory)

    original = method

    def _wrapper(*args: P.args, **kwargs: P.kwargs) -> R | None:
        try:
            return original(*args, **kwargs)
        except Exception as exc:
            import grpc

            if isinstance(exc, grpc.RpcError):
                raise

            status_name, error_message = classify_exception(exc)
            status_code = status_code_from_name(status_name)
            request, context = extract_request_context(args)
            log_and_set_metadata(original.__name__, context, exc, error_message)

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
