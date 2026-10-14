"""Process-local asynchronous client runtime for embedded project integrations."""

from __future__ import annotations

import asyncio
import atexit
import concurrent.futures
import contextvars
import logging
import os
import threading
from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol, TypeVar, runtime_checkable

from contextunity.core.sdk.types import ContextUnitPayload, JsonDict

if TYPE_CHECKING:
    from contextunity.core.sdk.clients.router.async_client import RouterClient
    from contextunity.core.sdk.models import UnitMetrics
    from contextunity.core.sdk.responses import StreamPayload
    from contextunity.core.sdk.streaming.bidi import StreamLoopControl


_logger = logging.getLogger(__name__)
_T = TypeVar("_T")
_CURRENT_BEARER: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "contextunity_current_bearer", default=None
)


class _CurrentBearerProvider:
    """Read the bearer bound to the active SDK call without storing it on the shared client."""

    def __call__(self) -> str:
        bearer = _CURRENT_BEARER.get()
        if not bearer:
            raise PermissionError("A request-bound ContextUnity bearer is required")
        return bearer


@runtime_checkable
class _ClosableAsyncIterator(Protocol):
    async def aclose(self) -> None: ...


async def _close_async_iterator(iterator: AsyncIterator[_T]) -> None:
    """Close an async iterator when it exposes asynchronous cleanup."""
    if isinstance(iterator, _ClosableAsyncIterator):
        await iterator.aclose()


class ExecutorLease(Protocol):
    def release(self) -> None: ...


class ProjectRuntime(Protocol):
    def initialize(self) -> None: ...

    def start_bootstrap(
        self,
        bootstrap_factory: Callable[[RouterClient], Coroutine[object, object, None]],
        *,
        control: StreamLoopControl,
        lease: ExecutorLease,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class _RuntimeKey:
    process_id: int
    manifest_path: str
    project_id: str
    router_url: str


class _ProjectRuntime:
    """Own one Router client and event-loop thread for a manifest identity."""

    def __init__(self, *, key: _RuntimeKey) -> None:
        self.key: _RuntimeKey = key
        self._ready: threading.Event = threading.Event()
        self._thread: threading.Thread = threading.Thread(
            target=self._run_loop,
            name=f"cu-sdk-{key.project_id}",
            daemon=True,
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: RouterClient | None = None
        self._bootstrap_task: asyncio.Task[None] | None = None
        self._stream_control: StreamLoopControl | None = None
        self._executor_lease: ExecutorLease | None = None
        self._lease_released: bool = False
        self._closed: bool = False
        self._lock: threading.Lock = threading.Lock()
        self._thread.start()
        if not self._ready.wait(timeout=10.0):
            raise RuntimeError(f"SDK event loop did not start for project {key.project_id}")

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        loop.run_forever()

        pending = asyncio.all_tasks(loop)
        for task in pending:
            _ = task.cancel()
        if pending:
            _ = loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.close()

    async def _get_client(self) -> RouterClient:
        if self._client is None:
            from contextunity.core.sdk.clients.router import RouterClient

            host = self.key.router_url or None
            self._client = RouterClient(host=host, token=_CurrentBearerProvider())
        return self._client

    def _submit(self, coroutine: Coroutine[object, object, _T]) -> concurrent.futures.Future[_T]:
        with self._lock:
            if self._closed:
                raise RuntimeError(f"SDK runtime for project {self.key.project_id} is closed")
            loop = self._loop
        if loop is None:
            raise RuntimeError(f"SDK event loop is unavailable for project {self.key.project_id}")
        return asyncio.run_coroutine_threadsafe(coroutine, loop)

    def initialize(self) -> None:
        """Create the reusable Router channel on the owned event loop."""
        _ = self._submit(self._get_client()).result(timeout=10.0)

    async def _start_bootstrap(
        self,
        bootstrap_factory: Callable[[RouterClient], Coroutine[object, object, None]],
        control: StreamLoopControl,
        lease: ExecutorLease,
    ) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError(f"SDK runtime for project {self.key.project_id} is closed")
            if self._bootstrap_task is not None:
                raise RuntimeError(f"SDK bootstrap already started for project {self.key.project_id}")
            self._stream_control = control
            self._executor_lease = lease
            self._lease_released = False
        client = await self._get_client()
        bootstrap_coroutine = bootstrap_factory(client)
        with self._lock:
            if self._closed:
                bootstrap_coroutine.close()
                should_release = True
            else:
                should_release = False
                self._bootstrap_task = asyncio.create_task(
                    bootstrap_coroutine,
                    name=f"cu-bootstrap-{self.key.project_id}",
                )
                self._bootstrap_task.add_done_callback(self._bootstrap_finished)
        if should_release:
            self._release_executor_lease()
            raise RuntimeError(f"SDK runtime for project {self.key.project_id} is closed")

    def _bootstrap_finished(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            _logger.error(
                "Bootstrap runtime failed for project %s",
                self.key.project_id,
                exc_info=(type(error), error, error.__traceback__),
            )

    def start_bootstrap(
        self,
        bootstrap_factory: Callable[[RouterClient], Coroutine[object, object, None]],
        *,
        control: StreamLoopControl,
        lease: ExecutorLease,
    ) -> None:
        """Start one bootstrap coroutine on the shared project event loop."""
        _ = self._submit(self._start_bootstrap(bootstrap_factory, control, lease)).result(timeout=10.0)

    def _release_executor_lease(self) -> None:
        with self._lock:
            if self._lease_released or self._executor_lease is None:
                return
            self._lease_released = True
            lease = self._executor_lease
        try:
            lease.release()
        except Exception:
            _logger.exception("Failed to release executor lease for project %s", self.key.project_id)

    async def execute_agent(
        self,
        *,
        bearer: str,
        graph_name: str,
        payload: ContextUnitPayload | None,
        metadata: JsonDict | None,
    ) -> ContextUnitPayload:
        """Run one authenticated unary Router call using the shared transport."""

        async def _call() -> ContextUnitPayload:
            client = await self._get_client()
            token = _CURRENT_BEARER.set(bearer)
            try:
                return await client.execute_agent(graph_name, payload, metadata)
            finally:
                _CURRENT_BEARER.reset(token)

        return await asyncio.wrap_future(self._submit(_call()))

    async def stream_agent(
        self,
        *,
        bearer: str,
        graph_name: str,
        payload: ContextUnitPayload | None,
        metadata: JsonDict | None,
    ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:
        """Relay one authenticated Router stream to the caller's event loop."""
        caller_loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, StreamPayload, UnitMetrics | None]] = asyncio.Queue(maxsize=2)
        terminal: tuple[Literal["end", "error"], BaseException | None] | None = None
        wake = asyncio.Event()
        handoff_lock = threading.Lock()
        handoff_cancelled = threading.Event()
        pending_handoff: concurrent.futures.Future[None] | None = None
        pump_started: concurrent.futures.Future[None] = concurrent.futures.Future()
        pump_finished: concurrent.futures.Future[None] = concurrent.futures.Future()

        def _publish_terminal(kind: Literal["end", "error"], error: BaseException | None) -> None:
            nonlocal terminal
            if handoff_cancelled.is_set() or terminal is not None:
                return
            terminal = (kind, error)
            wake.set()

        def _signal_terminal(kind: Literal["end", "error"], error: BaseException | None) -> None:
            if handoff_cancelled.is_set():
                return
            try:
                caller_loop.call_soon_threadsafe(_publish_terminal, kind, error)
            except RuntimeError:
                _logger.debug("Router stream caller loop closed before terminal delivery for %s", self.key.project_id)

        async def _put(item: tuple[str, StreamPayload, UnitMetrics | None]) -> None:
            nonlocal pending_handoff

            async def _enqueue() -> None:
                await queue.put(item)
                wake.set()

            with handoff_lock:
                if handoff_cancelled.is_set():
                    raise asyncio.CancelledError
                enqueue = asyncio.run_coroutine_threadsafe(_enqueue(), caller_loop)
                pending_handoff = enqueue
            try:
                await asyncio.wrap_future(enqueue)
            finally:
                with handoff_lock:
                    if pending_handoff is enqueue:
                        pending_handoff = None

        async def _consume(
            stream: AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]],
        ) -> BaseException | None:
            source_error: BaseException | None = None
            try:
                async for event in stream:
                    await _put(event)
            except asyncio.CancelledError:
                try:
                    await _close_async_iterator(stream)
                except BaseException:
                    _logger.exception("Failed to close cancelled Router stream for project %s", self.key.project_id)
                raise
            except BaseException as exc:
                source_error = exc
                try:
                    await _close_async_iterator(stream)
                except BaseException:
                    _logger.exception(
                        "Failed to close failed Router stream for project %s; preserving its source error",
                        self.key.project_id,
                    )
            else:
                try:
                    await _close_async_iterator(stream)
                except BaseException as exc:
                    source_error = exc
            return source_error

        async def _pump() -> None:
            token: contextvars.Token[str | None] | None = None
            try:
                source_error: BaseException | None = None
                try:
                    if handoff_cancelled.is_set():
                        return
                    client = await self._get_client()
                    if handoff_cancelled.is_set():
                        return
                    token = _CURRENT_BEARER.set(bearer)
                    stream = client.stream_agent(graph_name, payload, metadata)
                    source_error = await _consume(stream)
                except asyncio.CancelledError as exc:
                    if not handoff_cancelled.is_set():
                        source_error = exc
                except BaseException as exc:
                    source_error = exc

                if not handoff_cancelled.is_set():
                    if source_error is None:
                        _signal_terminal("end", None)
                    else:
                        _signal_terminal("error", source_error)
            finally:
                if token is not None:
                    _CURRENT_BEARER.reset(token)

        async def _run_pump() -> None:
            if not pump_started.done():
                pump_started.set_result(None)
            try:
                await _pump()
            finally:
                if not pump_finished.done():
                    pump_finished.set_result(None)

        pump_future = self._submit(_run_pump())
        primary_error: BaseException | None = None
        try:
            while True:
                try:
                    event = queue.get_nowait()
                except asyncio.QueueEmpty:
                    if terminal is not None:
                        kind, error = terminal
                        if kind == "error":
                            if error is not None:
                                raise error
                            raise RuntimeError("Router stream failed without an error value")
                        await asyncio.wrap_future(pump_future)
                        return
                    wake.clear()
                    await wake.wait()
                    continue
                yield event
        except BaseException as exc:
            if not isinstance(exc, GeneratorExit):
                primary_error = exc
            raise
        finally:
            handoff_cancelled.set()
            with handoff_lock:
                pending = pending_handoff
            if pending is not None:
                _ = pending.cancel()

            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.wrap_future(pump_started)),
                    timeout=2.0,
                )
                _ = pump_future.cancel()
                await asyncio.wait_for(
                    asyncio.shield(asyncio.wrap_future(pump_finished)),
                    timeout=2.0,
                )
            except BaseException as cleanup_error:
                if primary_error is None:
                    raise RuntimeError("Router stream pump did not stop within its cleanup bound") from cleanup_error
                _logger.error(
                    "Router stream cleanup failed for project %s while preserving the caller's primary exception",
                    self.key.project_id,
                    exc_info=(type(cleanup_error), cleanup_error, cleanup_error.__traceback__),
                )

    def close(self, *, timeout: float = 5.0) -> bool:
        """Close the shared gRPC channel and stop the event-loop thread within a bound."""
        with self._lock:
            if self._closed:
                return not self._thread.is_alive()
            self._closed = True
            loop = self._loop

        if loop is None or not self._thread.is_alive():
            return True

        async def _close_client() -> None:
            try:
                if self._stream_control is not None:
                    self._stream_control.cancel()
                task = self._bootstrap_task
                if task is not None and not task.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
                    except TimeoutError:
                        _ = task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
            finally:
                try:
                    if self._client is not None:
                        await asyncio.wait_for(self._client.close(), timeout=timeout)
                finally:
                    self._release_executor_lease()

        try:
            asyncio.run_coroutine_threadsafe(_close_client(), loop).result(timeout=timeout)
        except Exception:
            _logger.exception("Failed to close ContextUnity transport for project %s", self.key.project_id)
        finally:
            _ = loop.call_soon_threadsafe(loop.stop)
            self._thread.join(timeout=timeout)
        return not self._thread.is_alive()


_RUNTIME_LOCK = threading.RLock()
_RUNTIMES: dict[_RuntimeKey, _ProjectRuntime] = {}
_registry_pid = os.getpid()


def _runtime_for(*, manifest_path: str, project_id: str, router_url: str) -> _ProjectRuntime:
    """Return the process-local runtime for one canonical manifest identity."""
    global _registry_pid
    process_id = os.getpid()
    with _RUNTIME_LOCK:
        if process_id != _registry_pid:
            _RUNTIMES.clear()
            _registry_pid = process_id
        key = _RuntimeKey(process_id, manifest_path, project_id, router_url)
        runtime = _RUNTIMES.get(key)
        if runtime is None:
            runtime = _ProjectRuntime(key=key)
            _RUNTIMES[key] = runtime
        return runtime


def get_project_runtime(*, manifest_path: str, project_id: str, router_url: str) -> ProjectRuntime:
    """Return the process-local runtime for the canonical manifest identity."""
    return _runtime_for(manifest_path=manifest_path, project_id=project_id, router_url=router_url)


class ContextUnityClient:
    """Request-scoped authenticated Router client over a shared project runtime."""

    def __init__(
        self,
        *,
        manifest_path: str,
        project_id: str,
        router_url: str,
        bearer: str,
    ) -> None:
        """Bind one signed bearer to a validated project runtime.

        Args:
            manifest_path: Resolved path that defines the runtime identity.
            project_id: Canonical project id from that manifest.
            router_url: Resolved Router endpoint, or an empty value for discovery.
            bearer: Verified serialized request token used only by this facade.

        Raises:
            ValueError: If the project id or request bearer is empty.
        """
        if not project_id.strip():
            raise ValueError("ContextUnityClient requires a non-empty project id")
        if not bearer.strip():
            raise ValueError("ContextUnityClient requires a non-empty request bearer")
        self._runtime: _ProjectRuntime = _runtime_for(
            manifest_path=manifest_path,
            project_id=project_id,
            router_url=router_url,
        )
        self._bearer: str = bearer.strip()

    async def execute_agent(
        self,
        graph_name: str,
        payload: ContextUnitPayload | None = None,
        metadata: JsonDict | None = None,
    ) -> ContextUnitPayload:
        """Execute a Router graph with this request's signed caller identity."""
        return await self._runtime.execute_agent(
            bearer=self._bearer,
            graph_name=graph_name,
            payload=payload,
            metadata=metadata,
        )

    async def stream_agent(
        self,
        graph_name: str,
        payload: ContextUnitPayload | None = None,
        metadata: JsonDict | None = None,
    ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:
        """Stream Router graph events while retaining request-scoped authorization."""
        stream = self._runtime.stream_agent(
            bearer=self._bearer,
            graph_name=graph_name,
            payload=payload,
            metadata=metadata,
        )
        try:
            async for event in stream:
                yield event
        finally:
            await _close_async_iterator(stream)


def initialize_contextunity_runtime(
    *,
    manifest_path: str,
    project_id: str,
    router_url: str,
) -> None:
    """Start the shared project runtime and create its reusable Router channel."""
    _runtime_for(manifest_path=manifest_path, project_id=project_id, router_url=router_url).initialize()


def close_contextunity_runtimes(*, timeout: float = 5.0) -> bool:
    """Close all process-local SDK runtimes within the supplied time bound."""
    with _RUNTIME_LOCK:
        runtimes = tuple(_RUNTIMES.values())
        _RUNTIMES.clear()
    results = [runtime.close(timeout=timeout) for runtime in runtimes]
    return all(results)


_ = atexit.register(close_contextunity_runtimes)


__all__ = [
    "ContextUnityClient",
    "close_contextunity_runtimes",
    "initialize_contextunity_runtime",
]
