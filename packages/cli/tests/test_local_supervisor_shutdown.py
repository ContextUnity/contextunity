"""LocalSupervisor shutdown contracts."""

from __future__ import annotations

import asyncio

import pytest
from contextunity.cli.local.supervisor import LocalSupervisor


@pytest.mark.asyncio
async def test_run_forever_shutdowns_on_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor._shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    shutdown_called = asyncio.Event()

    async def fake_run_embedded() -> None:
        await asyncio.Event().wait()

    async def fake_shutdown() -> None:
        shutdown_called.set()

    monkeypatch.setattr(supervisor, "_run_embedded", fake_run_embedded)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_forever())
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert shutdown_called.is_set()
