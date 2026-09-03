"""Tests for (UUID guard) in ``astream_tracer_replay``.

The original ``_as_uuid`` did ``UUID(str(value))`` which raises ``ValueError``
on empty or malformed input and crashes the StreamAgent replay loop in
production. The fix returns ``None`` for non-coercible values and the
caller skips the event.
"""

from __future__ import annotations

import uuid

import pytest

from contextunity.router.modules.observability.astream_tracer_replay import (
    replay_astream_event_to_tracer,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer


@pytest.mark.asyncio
async def test_replay_skips_event_with_empty_run_id() -> None:
    """Replay loop must not crash on missing run_id; it should skip the event."""
    tracer = BrainAutoTracer()
    event: dict[str, object] = {
        "event": "on_chain_start",
        "name": "LangGraph",
        "run_id": "",
        "parent_ids": [],
        "tags": [],
        "metadata": {},
        "data": {"input": {}},
    }
    await replay_astream_event_to_tracer(tracer, event)
    assert len(tracer.spans) == 0


@pytest.mark.asyncio
async def test_replay_skips_event_with_no_run_id_key() -> None:
    """Replay loop must not crash when run_id key is absent."""
    tracer = BrainAutoTracer()
    event: dict[str, object] = {
        "event": "on_chain_start",
        "name": "LangGraph",
        "parent_ids": [],
        "tags": [],
        "metadata": {},
        "data": {"input": {}},
    }
    await replay_astream_event_to_tracer(tracer, event)
    assert len(tracer.spans) == 0


@pytest.mark.asyncio
async def test_replay_processes_event_with_valid_run_id() -> None:
    """Replay should still work correctly for well-formed events."""
    tracer = BrainAutoTracer()
    run_id = uuid.uuid4()
    event: dict[str, object] = {
        "event": "on_chain_start",
        "name": "LangGraph",
        "run_id": str(run_id),
        "parent_ids": [],
        "tags": [],
        "metadata": {},
        "data": {"input": {}},
    }
    await replay_astream_event_to_tracer(tracer, event)
    assert str(run_id) in tracer.spans


pytestmark = pytest.mark.ordinary
