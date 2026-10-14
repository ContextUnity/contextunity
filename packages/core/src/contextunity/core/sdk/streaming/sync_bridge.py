"""Sync bridge for RouterClient streaming in sync environments.

Combines:
- Async RouterClient lifecycle (connect/disconnect)
- Async-to-sync iterator bridge (dedicated event loop in background thread)
- Optional heartbeat injection to prevent proxy timeouts

Usage in a Django/WSGI SSE view::

    from contextunity.core.sdk.streaming import sync_router_stream

    def my_sse_view(request):
        for item in sync_router_stream(
            graph_name="contextmed",
            payload={"messages": [...]},
            metadata={"user_id": "alice"},
            heartbeat_timeout=2.0,
        ):
            if item is None:
                yield ": heartbeat\\n\\n"
                continue
            event_type, event_data, metrics = item
            # handle progress / result / done / error

Usage in a sync script or Flask view (no heartbeats)::

    for event_type, event_data, metrics in sync_router_stream(
        graph_name="rlm_bulk_matcher",
        payload={"intent": "match"},
    ):
        print(event_type, event_data)
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import queue
import threading
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Generator, Iterator
from typing import TYPE_CHECKING, Generic, Literal, NamedTuple, Protocol, TypeVar, runtime_checkable

from contextunity.core.sdk.types import SyncIteratorFactory
from contextunity.core.types import ContextUnitPayload, JsonDict

if TYPE_CHECKING:
    from contextunity.core.sdk.client import ContextUnityClient
    from contextunity.core.sdk.models import UnitMetrics
    from contextunity.core.sdk.responses import StreamPayload

T = TypeVar("T")
_logger = logging.getLogger(__name__)


class _StreamDataMsg(NamedTuple, Generic[T]):
    tag: Literal["data"]
    item: T


class _StreamErrorMsg(NamedTuple):
    tag: Literal["error"]
    exc: BaseException


class _StreamDoneMsg(NamedTuple):
    tag: Literal["done"]


_StreamMsg = _StreamDataMsg[T] | _StreamErrorMsg | _StreamDoneMsg

# Shared thread pool for all synchronous streaming across the application
# to prevent thread explosion under load.
_STREAM_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=10, thread_name_prefix="cu-stream")
_STREAM_QUEUE_SIZE = 2
_STREAM_WORKER_SHUTDOWN_TIMEOUT = 2.0


@runtime_checkable
class _ClosableAsyncIterator(Protocol):
    async def aclose(self) -> None: ...


@runtime_checkable
class _ClosableIterator(Protocol):
    def close(self) -> None: ...


class _StreamWorkerControl:
    """Coordinate bounded shutdown of one synchronous stream worker."""

    def __init__(self) -> None:
        self._cancelled = threading.Event()
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._cancel_pending: Callable[[], None] | None = None

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop
            cancel_pending = self._cancel_pending
        if self.cancelled and cancel_pending is not None:
            self._schedule_cancel(loop, cancel_pending)

    def attach_pending(self, cancel_pending: Callable[[], None]) -> None:
        with self._lock:
            self._cancel_pending = cancel_pending
            loop = self._loop
        if self.cancelled and loop is not None:
            self._schedule_cancel(loop, cancel_pending)

    def clear_pending(self) -> None:
        with self._lock:
            self._cancel_pending = None

    def clear_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            if self._loop is loop:
                self._loop = None
                self._cancel_pending = None

    def try_start(self) -> bool:
        """Atomically decide whether a queued worker may begin its source."""
        with self._lock:
            return not self._cancelled.is_set()

    def cancel(self) -> None:
        with self._lock:
            self._cancelled.set()
            loop = self._loop
            cancel_pending = self._cancel_pending
        if loop is not None and cancel_pending is not None:
            self._schedule_cancel(loop, cancel_pending)

    @staticmethod
    def _schedule_cancel(
        loop: asyncio.AbstractEventLoop,
        cancel_pending: Callable[[], None],
    ) -> None:
        try:
            loop.call_soon_threadsafe(cancel_pending)
        except RuntimeError:
            pass


async def _close_async_iterator(iterator: AsyncIterator[T]) -> None:
    """Close a streaming iterator when it exposes asynchronous cleanup."""
    if isinstance(iterator, _ClosableAsyncIterator):
        await iterator.aclose()


def _stream_with_heartbeat(
    generator_func: SyncIteratorFactory[T],
    timeout: float = 2.0,
    *,
    control: _StreamWorkerControl | None = None,
) -> Generator[T | None]:
    """Wrap a blocking generator with heartbeat injection.

    Runs *generator_func* in a background thread. When the generator
    produces no items within *timeout* seconds, yields ``None`` so the
    caller can emit a keepalive (e.g. SSE comment line).

    Args:
        generator_func: Factory returning the blocking iterator.
        timeout: Seconds to wait before yielding a heartbeat ``None``.
        control: Optional lifecycle controller for the stream source.

    Yields:
        Items from the generator, or ``None`` for heartbeats.
    """
    q: queue.Queue[_StreamMsg[T]] = queue.Queue(maxsize=_STREAM_QUEUE_SIZE)
    worker_control = control or _StreamWorkerControl()

    def _offer(msg: _StreamMsg[T]) -> bool:
        while not worker_control.cancelled:
            try:
                q.put(msg, timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def _worker() -> None:
        stream: Iterator[T] | None = None
        try:
            if not worker_control.try_start():
                return
            stream = iter(generator_func())
            for item in stream:
                if worker_control.cancelled or not _offer(_StreamDataMsg("data", item)):
                    break
        except asyncio.CancelledError as exc:
            if not worker_control.cancelled:
                _ = _offer(_StreamErrorMsg("error", exc))
        except Exception as exc:
            if not worker_control.cancelled:
                _ = _offer(_StreamErrorMsg("error", exc))
        else:
            if not worker_control.cancelled:
                _ = _offer(_StreamDoneMsg("done"))
        finally:
            if isinstance(stream, _ClosableIterator):
                stream.close()

    worker = _STREAM_POOL.submit(_worker)
    primary_error: BaseException | None = None

    try:
        while True:
            try:
                msg = q.get(timeout=timeout)
            except queue.Empty:
                yield None  # Signal caller to emit a heartbeat
                continue

            if isinstance(msg, _StreamDataMsg):
                yield msg.item
            elif isinstance(msg, _StreamErrorMsg):
                raise msg.exc
            else:
                break
    except BaseException as exc:
        if not isinstance(exc, GeneratorExit):
            primary_error = exc
        raise
    finally:
        worker_control.cancel()
        _ = worker.cancel()
        try:
            _ = worker.result(timeout=_STREAM_WORKER_SHUTDOWN_TIMEOUT)
        except concurrent.futures.CancelledError:
            pass
        except concurrent.futures.TimeoutError as exc:
            if primary_error is None:
                raise RuntimeError("Synchronous Router stream worker did not stop within its cleanup bound") from exc
        except BaseException:
            if primary_error is None:
                raise


def _make_sync_generator(
    *,
    graph_name: str,
    payload: ContextUnitPayload | None,
    metadata: JsonDict | None,
    host: str | None,
    client: ContextUnityClient | None = None,
    control: _StreamWorkerControl | None = None,
) -> Generator[tuple[str, StreamPayload, UnitMetrics | None]]:
    """Sync generator that bridges async RouterClient via a private event loop.

    Each item is yielded one-by-one — true streaming, not batch-then-yield.
    """
    loop = asyncio.new_event_loop()
    if control is not None:
        control.attach_loop(loop)

    async def _stream() -> AsyncGenerator[tuple[str, StreamPayload, UnitMetrics | None], None]:
        from contextunity.core.sdk.clients.router import RouterClient

        router_context: RouterClient | None = None
        router_client: ContextUnityClient | RouterClient | None = client
        stream: AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]] | None = None
        source_error: BaseException | None = None
        entered = False
        try:
            if router_client is None:
                router_client = RouterClient(host=host)
                router_context = router_client
                await router_client.__aenter__()
                entered = True

            assert router_client is not None
            stream = router_client.stream_agent(
                graph_name=graph_name,
                payload=payload,
                metadata=metadata,
            )
            async for item in stream:
                yield item
        except BaseException as exc:
            source_error = exc
            raise
        finally:
            if stream is not None:
                try:
                    await _close_async_iterator(stream)
                except BaseException as cleanup_error:
                    if source_error is None:
                        raise
                    _logger.error(
                        "Router stream iterator cleanup failed while preserving its source exception",
                        exc_info=(type(cleanup_error), cleanup_error, cleanup_error.__traceback__),
                    )
            if router_context is not None and entered:
                try:
                    await router_context.__aexit__(None, None, None)
                except BaseException as cleanup_error:
                    if source_error is None:
                        raise
                    _logger.error(
                        "Router client cleanup failed while preserving its source exception",
                        exc_info=(type(cleanup_error), cleanup_error, cleanup_error.__traceback__),
                    )

    ait = _stream()
    try:
        while True:
            pending = loop.create_task(ait.__anext__())
            if control is not None:

                def _cancel_pending() -> None:
                    _ = pending.cancel()

                control.attach_pending(_cancel_pending)
            try:
                yield loop.run_until_complete(pending)
            except StopAsyncIteration:
                break
            except asyncio.CancelledError:
                if control is None or not control.cancelled:
                    raise
                return
            finally:
                if control is not None:
                    control.clear_pending()
    finally:
        try:
            loop.run_until_complete(ait.aclose())
        finally:
            if control is not None:
                control.clear_loop(loop)
            loop.close()


def sync_router_stream(
    *,
    graph_name: str,
    payload: ContextUnitPayload | None = None,
    metadata: JsonDict | None = None,
    host: str | None = None,
    client: ContextUnityClient | None = None,
    heartbeat_timeout: float | None = None,
) -> Generator[tuple[str, StreamPayload, UnitMetrics | None] | None]:
    """Stream a Router graph synchronously.

    Designed for any sync environment that needs to consume
    ``RouterClient.stream_agent()`` — Django WSGI, Flask, CLI scripts.

    Args:
        graph_name: Name of the registered graph.
        payload: Graph input state.
        metadata: Per-call metadata (e.g. ``user_id``).
        host: Optional explicit gRPC host address.
        client: Optional request-scoped client that owns the shared SDK runtime.
        heartbeat_timeout: If set, wraps the stream with heartbeat injection
            — yielding ``None`` every ``heartbeat_timeout`` seconds when the
            gRPC stream is idle.  Set this for SSE endpoints to prevent
            proxy timeouts.  ``None`` (default) = no heartbeats, plain sync
            iteration.

    Yields:
        ``(event_type, event_data, metrics)`` tuples from the Router stream.
        When ``heartbeat_timeout`` is set, also yields ``None`` for heartbeat
        signals.
    """
    if client is not None and host is not None:
        raise ValueError("host cannot be combined with a request-scoped client")

    if heartbeat_timeout is not None:
        control = _StreamWorkerControl()
        yield from _stream_with_heartbeat(
            lambda: _make_sync_generator(
                graph_name=graph_name,
                payload=payload,
                metadata=metadata,
                host=host,
                client=client,
                control=control,
            ),
            timeout=heartbeat_timeout,
            control=control,
        )
    else:
        yield from _make_sync_generator(
            graph_name=graph_name,
            payload=payload,
            metadata=metadata,
            host=host,
            client=client,
        )


__all__ = ["sync_router_stream"]
