"""Serve an async server context on its own loop for tests that drive sync CLI commands."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Generator
from concurrent.futures import Future
from contextlib import AbstractAsyncContextManager, contextmanager

_DEADLINE_S = 5.0


@contextmanager
def serve_in_thread[Served](serve: Callable[[], AbstractAsyncContextManager[Served]]) -> Generator[Served]:
    """Enter ``serve()`` on a background loop and yield what it yields.

    A CLI command calls ``asyncio.run()`` on the test thread, so its server needs a
    separate loop. A startup error reaches the caller unchanged; a teardown error,
    or a server that outlives the deadline, is raised on exit.
    """
    ready: Future[Served] = Future()
    stop = threading.Event()
    teardown_errors: list[BaseException] = []

    async def _hold() -> None:
        async with serve() as served:
            ready.set_result(served)
            while not stop.is_set():
                await asyncio.sleep(0.02)

    def _run() -> None:
        try:
            asyncio.run(_hold())
        except BaseException as exc:
            if ready.done():
                teardown_errors.append(exc)
            else:
                ready.set_exception(exc)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    try:
        yield ready.result(timeout=_DEADLINE_S)
    finally:
        stop.set()
        thread.join(timeout=_DEADLINE_S)
        assert not thread.is_alive(), "Background server did not stop before its deadline"
        if teardown_errors:
            raise teardown_errors[0]


__all__ = ["serve_in_thread"]
