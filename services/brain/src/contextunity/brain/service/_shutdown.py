"""Bounded shutdown ownership for Brain background tasks."""

from __future__ import annotations

import asyncio

from contextunity.brain.core.exceptions import ContextbrainError

_COOPERATIVE_STOP_TIMEOUT_SECONDS = 2.0
_CANCELLATION_STOP_TIMEOUT_SECONDS = 2.0


class TaskShutdownTimeout(ContextbrainError):
    """An owned task ignored both shutdown deadlines."""

    code = "BRAIN_TASK_SHUTDOWN_TIMEOUT"


async def stop_owned_task(
    task: asyncio.Task[None],
    *,
    stop: asyncio.Event | None = None,
) -> BaseException | None:
    """Stop a task cooperatively, then by cancellation, without releasing ownership."""
    if stop is not None:
        stop.set()
    if task.done():
        return _task_failure(task, cancelled_by_owner=False)
    try:
        await asyncio.wait_for(
            asyncio.shield(task),
            timeout=_COOPERATIVE_STOP_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        task.cancel()
        try:
            await asyncio.wait_for(
                asyncio.shield(task),
                timeout=_CANCELLATION_STOP_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            return TaskShutdownTimeout(
                "owned task ignored cooperative and cancellation shutdown deadlines",
                task_name=task.get_name(),
                cooperative_timeout_seconds=_COOPERATIVE_STOP_TIMEOUT_SECONDS,
                cancellation_timeout_seconds=_CANCELLATION_STOP_TIMEOUT_SECONDS,
            )
        except asyncio.CancelledError:
            return None
        except BaseException as exc:
            return exc
        return None
    except asyncio.CancelledError as cancellation:
        current_task = asyncio.current_task()
        if current_task is not None and current_task.cancelling():
            task.cancel()
            try:
                await asyncio.wait_for(
                    asyncio.shield(task),
                    timeout=_CANCELLATION_STOP_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                return BaseExceptionGroup(
                    "Shutdown cancellation left an owned task running",
                    [
                        cancellation,
                        TaskShutdownTimeout(
                            "owned task ignored cancellation shutdown deadline",
                            task_name=task.get_name(),
                            cancellation_timeout_seconds=_CANCELLATION_STOP_TIMEOUT_SECONDS,
                        ),
                    ],
                )
            except asyncio.CancelledError:
                return cancellation
            except BaseException as exc:
                return BaseExceptionGroup(
                    "Shutdown cancellation and task cleanup failed",
                    [cancellation, exc],
                )
        return cancellation
    except BaseException as exc:
        return exc
    return None


def _task_failure(task: asyncio.Task[None], *, cancelled_by_owner: bool) -> BaseException | None:
    try:
        task.result()
    except asyncio.CancelledError as exc:
        return None if cancelled_by_owner else exc
    except BaseException as exc:
        return exc
    return None


__all__ = ["TaskShutdownTimeout", "stop_owned_task"]
