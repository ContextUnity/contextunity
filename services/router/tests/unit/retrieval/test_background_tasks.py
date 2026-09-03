"""Public lifecycle tests for fire-and-forget retrieval tasks."""

from __future__ import annotations

import asyncio

import pytest

from contextunity.router.modules.retrieval.rag import background_tasks


@pytest.mark.asyncio
async def test_spawn_background_task_retains_reference_until_done() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow() -> str:
        started.set()
        await release.wait()
        return "ok"

    task = background_tasks.spawn_background_task(_slow())
    assert task is not None

    await started.wait()
    assert not task.done()

    release.set()
    assert await task == "ok"


@pytest.mark.asyncio
async def test_spawn_background_task_logs_exception() -> None:
    async def _fail() -> None:
        raise ValueError("dual-read boom")

    task = background_tasks.spawn_background_task(_fail())
    assert task is not None
    with pytest.raises(ValueError, match="dual-read boom"):
        await task


pytestmark = pytest.mark.ordinary
