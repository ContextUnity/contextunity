"""Strong references for fire-and-forget asyncio tasks in RAG retrieval."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import TypeVar

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

_T = TypeVar("_T")

# Bound the live-task set so high RPS cannot grow unbounded references.
_MAX_BACKGROUND_TASKS = 512
_background_tasks: set[asyncio.Task[object]] = set()


def spawn_background_task(coro: Coroutine[object, object, _T]) -> asyncio.Task[_T] | None:
    """Schedule *coro* and retain a strong reference until it completes.

    Returns ``None`` (and closes *coro*) when the live-task set is at capacity.
    """
    if len(_background_tasks) >= _MAX_BACKGROUND_TASKS:
        logger.error(
            "Background task queue full (%s); dropping new task",
            _MAX_BACKGROUND_TASKS,
        )
        coro.close()
        return None

    task = asyncio.create_task(coro)
    _background_tasks.add(task)

    def _on_done(done: asyncio.Task[object]) -> None:
        _background_tasks.discard(done)
        if done.cancelled():
            return
        exc = done.exception()
        if exc is not None:
            logger.error("Background task failed: %s", exc, exc_info=exc)

    task.add_done_callback(_on_done)
    return task


__all__ = ["spawn_background_task"]
