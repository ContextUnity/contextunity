"""Execution-scope lifecycle tests for request-owned Brain read state."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable

import pytest

from contextunity.router.cortex.brain_reads.run_cache import get_active_brain_read_run_cache
from contextunity.router.service.mixins.execution.runtime_scope import (
    reset_execution_scope,
    setup_execution_scope,
)


async def _run_in_scope(operation: Awaitable[object]) -> object:
    scope = setup_execution_scope()
    try:
        return await operation
    finally:
        reset_execution_scope(scope)


def test_execution_scope_is_nested_and_idempotent() -> None:
    outer = setup_execution_scope()
    assert get_active_brain_read_run_cache() is outer.brain_read_cache
    inner = setup_execution_scope()
    assert get_active_brain_read_run_cache() is inner.brain_read_cache

    reset_execution_scope(inner)
    reset_execution_scope(inner)
    assert get_active_brain_read_run_cache() is outer.brain_read_cache

    reset_execution_scope(outer)
    reset_execution_scope(outer)
    assert get_active_brain_read_run_cache() is None


@pytest.mark.asyncio
async def test_execution_scope_cleans_success_failure_and_cancellation() -> None:
    async def succeeds() -> str:
        assert get_active_brain_read_run_cache() is not None
        return "ok"

    assert await _run_in_scope(succeeds()) == "ok"
    assert get_active_brain_read_run_cache() is None

    async def fails() -> None:
        assert get_active_brain_read_run_cache() is not None
        raise RuntimeError("failed")

    with pytest.raises(RuntimeError, match="failed"):
        await _run_in_scope(fails())
    assert get_active_brain_read_run_cache() is None

    entered = asyncio.Event()

    async def blocks() -> None:
        assert get_active_brain_read_run_cache() is not None
        entered.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(_run_in_scope(blocks()))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert get_active_brain_read_run_cache() is None


pytestmark = pytest.mark.ordinary
