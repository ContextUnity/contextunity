"""ASGI lifespan adapter for the ContextUnity process-local SDK runtime."""

from __future__ import annotations

import asyncio
import contextvars
import logging
from collections.abc import Callable
from enum import IntEnum

from asgiref.typing import (
    ASGI3Application,
    ASGIReceiveCallable,
    ASGIReceiveEvent,
    ASGISendCallable,
    ASGISendEvent,
    Scope,
)

from .client import close_project_runtimes, start_project_runtime

logger = logging.getLogger("contextunity.django.asgi")


async def _run_off_loop(func: Callable[[], None]) -> None:
    """Run ``func`` in a worker thread and wait for its end, then raise a cancellation that came meanwhile."""
    future = asyncio.get_running_loop().run_in_executor(None, contextvars.copy_context().run, func)
    cancelled: asyncio.CancelledError | None = None
    while not future.done():
        try:
            _ = await asyncio.wait([future])  # unlike a direct await, leaves the future alone when cancelled
        except asyncio.CancelledError as exc:
            cancelled = exc
    if cancelled is not None:
        if not future.cancelled() and (error := future.exception()) is not None:
            logger.error("ContextUnity lifespan step failed during cancellation", exc_info=error)
        raise cancelled
    future.result()


class _Phase(IntEnum):
    """Progress of the application; it advances before the server is told, so an early server event fits it."""

    UNTOUCHED = 0
    STARTING = 1
    STARTED = 2
    SHUTTING_DOWN = 3
    FINISHED = 4


class _LifespanRelay:
    """Carry one lifespan conversation between the server and the wrapped application."""

    def __init__(self, startup: ASGIReceiveEvent, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
        self._startup = startup
        self._receive = receive
        self._send = send
        self.phase = _Phase.UNTOUCHED
        self.closed = False
        self._task = asyncio.current_task()
        self._cancels = self._task.cancelling() if self._task is not None else 0

    def raise_if_cancelled(self) -> None:
        """Raise a cancellation by the server again, also after the application caught it."""
        if self._task is not None and self._task.cancelling() > self._cancels:
            raise asyncio.CancelledError

    async def receive(self) -> ASGIReceiveEvent:
        """Return the startup event first and the shutdown event after a completed startup; refuse other reads."""
        self.raise_if_cancelled()
        if self.phase is _Phase.UNTOUCHED:
            self.phase = _Phase.STARTING
            return self._startup
        if self.phase is not _Phase.STARTED:
            raise RuntimeError(f"Unexpected lifespan receive in {self.phase.name}")
        message = await self._receive()
        self.phase = _Phase.SHUTTING_DOWN
        return message

    async def send(self, message: ASGISendEvent) -> None:
        """Take the answer to the last event; refuse every other message, and ignore all after the last answer."""
        self.raise_if_cancelled()
        phase = self.phase
        if phase is _Phase.FINISHED:
            return
        if phase is _Phase.STARTING and message["type"] == "lifespan.startup.complete":
            await self.send_startup_complete()
        elif phase is _Phase.STARTING and message["type"] == "lifespan.startup.failed":
            await self.finish(message.get("message", ""))
        elif phase is _Phase.SHUTTING_DOWN and message["type"] == "lifespan.shutdown.failed":
            await self.finish(message.get("message", ""))
        elif phase is _Phase.SHUTTING_DOWN and message["type"] == "lifespan.shutdown.complete":
            await self.finish()
        else:
            self.phase = max(phase, _Phase.STARTING)  # it took part, so it supports lifespan
            raise RuntimeError(f"Unexpected {message['type']}")

    async def send_startup_complete(self) -> None:
        """Tell the server that the startup is complete; it may shut down before this returns."""
        self.phase = _Phase.STARTED
        await self._send({"type": "lifespan.startup.complete"})

    async def close_runtime(self) -> str | None:
        """Close the ContextUnity runtimes on the first call only; log and return the reason of a failure."""
        if self.closed:
            return None
        self.closed = True
        try:
            await _run_off_loop(close_project_runtimes)
        except Exception as exc:
            logger.exception("ContextUnity runtime shutdown failed")
            return str(exc)
        return None

    async def finish(self, *errors: str) -> None:
        """Close the ContextUnity runtimes, then send the last event once: a failure if anything failed."""
        was_started = self.phase >= _Phase.STARTED
        self.phase = _Phase.FINISHED
        close_error = await self.close_runtime()
        self.raise_if_cancelled()
        all_errors = errors if close_error is None else (*errors, close_error)
        reason = "; ".join(filter(None, all_errors))
        if not was_started:
            await self._send({"type": "lifespan.startup.failed", "message": reason})
        elif all_errors:
            await self._send({"type": "lifespan.shutdown.failed", "message": reason})
        else:
            await self._send({"type": "lifespan.shutdown.complete"})


class ContextUnityASGILifespan:
    """Run the ContextUnity runtime around the lifespan of a wrapped ASGI application.

    The runtime starts before the application and closes once after it, off the event loop, also when the server cancels
    the lifespan; then no last event is sent. An application that returns or raises before it reads or sends a lifespan
    event does not support lifespan and is served without it. Other failures, an unanswered event, and an unfinished
    runtime shutdown are reported as ``lifespan.startup.failed`` or, at shutdown, ``lifespan.shutdown.failed``.
    """

    def __init__(self, application: ASGI3Application) -> None:
        """Wrap a host ASGI application without replacing its HTTP factory."""
        self._application: ASGI3Application = application

    async def __call__(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None:
        """Handle the lifespan scope and pass all other scopes through unchanged."""
        if scope["type"] != "lifespan":
            await self._application(scope, receive, send)
            return

        relay = _LifespanRelay(await receive(), receive, send)
        try:
            try:
                await _run_off_loop(start_project_runtime)
            except Exception as exc:
                await relay.finish(str(exc))
                return

            errors: list[str] = []
            try:
                # Awaited here, not in a task: cancellation reaches the application and nothing is left running
                await self._application(scope, relay.receive, relay.send)
            except Exception as exc:
                relay.raise_if_cancelled()
                if relay.phase is _Phase.FINISHED:
                    raise
                errors.append(f"Wrapped application failed: {exc}")
                level = logging.DEBUG if relay.phase is _Phase.UNTOUCHED else logging.ERROR  # DEBUG: unsupported
                logger.log(level, "Lifespan application raised", exc_info=True)
            relay.raise_if_cancelled()
            if relay.phase is _Phase.FINISHED:
                return
            if relay.phase is _Phase.UNTOUCHED:
                errors = []
                await relay.send_startup_complete()
            elif not errors:
                event = "startup" if relay.phase is _Phase.STARTING else "shutdown"
                errors.append(f"Wrapped application did not answer lifespan.{event}")
            if relay.phase is _Phase.STARTED:
                _ = await relay.receive()  # the runtime serves requests until the server shuts down
            await relay.finish(*errors)
        finally:
            _ = await relay.close_runtime()


__all__ = ["ContextUnityASGILifespan"]
