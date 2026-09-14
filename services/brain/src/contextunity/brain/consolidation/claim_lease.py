"""Keep one private consolidation claim live across a remote side-effect boundary."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import TypeVar
from uuid import UUID

from contextunity.brain.storage.protocols.consolidation import ConsolidationRunStorageProtocol

from .models import StoredConsolidationRun

_Result = TypeVar("_Result")


class ConsolidationClaimLeaseLost(RuntimeError):
    """The caller no longer owns the live claim needed for a remote operation."""


async def execute_with_live_consolidation_claim(
    *,
    storage: ConsolidationRunStorageProtocol,
    record: StoredConsolidationRun,
    claim_id: UUID,
    operation: Callable[[], Awaitable[_Result]],
) -> _Result:
    """Run one remote operation while atomically renewing its private owner claim."""
    if not await _renew_claim(storage=storage, record=record, claim_id=claim_id):
        raise ConsolidationClaimLeaseLost
    operation_task = asyncio.ensure_future(operation())
    heartbeat_task = asyncio.create_task(
        _maintain_claim(storage=storage, record=record, claim_id=claim_id)
    )
    try:
        done, _ = await asyncio.wait(
            (operation_task, heartbeat_task),
            return_when=asyncio.FIRST_COMPLETED,
        )
        if operation_task not in done:
            operation_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await operation_task
            raise ConsolidationClaimLeaseLost
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat_task
        try:
            result = operation_task.result()
        except asyncio.CancelledError:
            raise
        except BaseException as error:
            if not await _renew_claim(storage=storage, record=record, claim_id=claim_id):
                raise ConsolidationClaimLeaseLost from error
            raise
        if not await _renew_claim(storage=storage, record=record, claim_id=claim_id):
            raise ConsolidationClaimLeaseLost
        return result
    except asyncio.CancelledError:
        operation_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await operation_task
        raise
    finally:
        if not heartbeat_task.done():
            heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat_task


async def _maintain_claim(
    *,
    storage: ConsolidationRunStorageProtocol,
    record: StoredConsolidationRun,
    claim_id: UUID,
) -> bool:
    """Return false as soon as an active claim cannot be renewed safely."""
    interval = storage.consolidation_claim_renewal_interval_seconds()
    if interval <= 0:
        return False
    while True:
        await asyncio.sleep(interval)
        if not await _renew_claim(storage=storage, record=record, claim_id=claim_id):
            return False


async def _renew_claim(
    *,
    storage: ConsolidationRunStorageProtocol,
    record: StoredConsolidationRun,
    claim_id: UUID,
) -> bool:
    """Contain storage failures as a lost lease, never an unsafe continuation."""
    try:
        return await storage.renew_consolidation_claim(record, claim_id=claim_id)
    except Exception:
        return False


__all__ = ("ConsolidationClaimLeaseLost", "execute_with_live_consolidation_claim")
