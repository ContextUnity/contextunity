"""Single-consumer runner for registered Forge maintenance jobs."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Callable
from contextlib import suppress

from contextunity.core.logging import get_contextunit_logger

from .errors import (
    ForgeJobCapacityError,
    ForgeJobConflictError,
    ForgeJobHandlerError,
    ForgeJobInvalidArgumentError,
    ForgeJobStorageError,
)
from .registry import ForgeJobRegistry
from .repository import ForgeJobRepository

HEARTBEAT_INTERVAL_SECONDS = 20.0
logger = get_contextunit_logger(__name__)


def _owner_identity() -> str:
    return f"forge-worker:{os.getpid()}:{uuid.uuid4()}"


async def _cancel(task: asyncio.Task[None]) -> None:
    if not task.done():
        task.cancel()
    with suppress(asyncio.CancelledError, ForgeJobConflictError):
        await task


async def run_forge_job_once(
    repository: ForgeJobRepository,
    workspace_id: str,
    registry: ForgeJobRegistry,
    *,
    owner: str | None = None,
    job_id: str | None = None,
    active_guard: Callable[[], bool] | None = None,
    effect_guard: Callable[[], None] | None = None,
    inactive_error_code: str = "workspace_changed",
    inactive_retryable: bool = False,
) -> bool:
    """Claim and execute one job, cancelling effects after lease/identity loss."""
    if effect_guard is not None:
        effect_guard()
    if active_guard is not None and not active_guard():
        return False
    claim = (
        repository.claim_job(
            job_id=job_id,
            workspace_id=workspace_id,
            owner=owner or _owner_identity(),
        )
        if job_id is not None
        else repository.claim(
            workspace_id=workspace_id,
            owner=owner or _owner_identity(),
        )
    )
    if claim is None:
        return False
    if active_guard is not None and not active_guard():
        repository.fail(claim, error_code=inactive_error_code, retryable=inactive_retryable)
        return True
    handler = registry.resolve(claim["kind"])
    if handler is None:
        repository.fail(claim, error_code="unregistered_kind", retryable=False)
        return True

    async def heartbeat() -> None:
        remaining = HEARTBEAT_INTERVAL_SECONDS
        while True:
            interval = min(1.0, remaining)
            await asyncio.sleep(interval)
            if active_guard is not None and not active_guard():
                raise ForgeJobConflictError("workspace identity changed")
            remaining -= interval
            if remaining <= 0:
                repository.renew(claim)
                remaining = HEARTBEAT_INTERVAL_SECONDS

    async def invoke_handler() -> None:
        if effect_guard is not None:
            effect_guard()
        await handler(claim)

    handler_task = asyncio.create_task(invoke_handler())
    heartbeat_task = asyncio.create_task(heartbeat())
    try:
        done, _pending = await asyncio.wait(
            {handler_task, heartbeat_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if heartbeat_task in done:
            heartbeat_error = heartbeat_task.exception()
            await _cancel(handler_task)
            if isinstance(heartbeat_error, ForgeJobConflictError):
                if active_guard is not None and not active_guard():
                    with suppress(ForgeJobConflictError):
                        repository.fail(
                            claim,
                            error_code=inactive_error_code,
                            retryable=inactive_retryable,
                        )
                return True
            if heartbeat_error is not None:
                raise heartbeat_error
            raise RuntimeError("Forge job heartbeat stopped unexpectedly")

        try:
            await handler_task
        except ForgeJobHandlerError as error:
            with suppress(ForgeJobConflictError):
                repository.fail(
                    claim,
                    error_code=error.error_code,
                    retryable=error.retryable,
                )
        except ForgeJobInvalidArgumentError:
            with suppress(ForgeJobConflictError):
                repository.fail(claim, error_code="invalid_job_contract", retryable=False)
        except ForgeJobStorageError:
            with suppress(ForgeJobConflictError):
                repository.fail(claim, error_code="job_storage_invalid", retryable=False)
        except ForgeJobCapacityError:
            with suppress(ForgeJobConflictError):
                repository.fail(claim, error_code="job_capacity_exceeded", retryable=False)
        except Exception:
            logger.exception(
                "Forge job handler failed",
                extra={"job_id": claim["job_id"], "kind": claim["kind"]},
            )
            with suppress(ForgeJobConflictError):
                repository.fail(claim, error_code="handler_failed", retryable=True)
    except asyncio.CancelledError:
        await _cancel(handler_task)
        await _cancel(heartbeat_task)
        raise
    finally:
        await _cancel(heartbeat_task)
    return True


__all__ = ["HEARTBEAT_INTERVAL_SECONDS", "run_forge_job_once"]
