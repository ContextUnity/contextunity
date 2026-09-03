"""Stream replay gracefully narrows non-object chain output."""

from __future__ import annotations

import uuid

import pytest

from contextunity.router.modules.observability.astream_tracer_replay import (
    replay_astream_event_to_tracer,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer


@pytest.mark.asyncio
@pytest.mark.parametrize("output", ["plain result", 42, None])
async def test_replay_narrows_non_object_chain_outputs(output: object) -> None:
    tracer = BrainAutoTracer()
    run_id = uuid.uuid4()
    start: dict[str, object] = {
        "event": "on_chain_start",
        "name": "planner",
        "run_id": str(run_id),
        "data": {"input": {}},
    }
    end: dict[str, object] = {
        "event": "on_chain_end",
        "name": "planner",
        "run_id": str(run_id),
        "data": {"output": output},
    }

    await replay_astream_event_to_tracer(tracer, start)
    await replay_astream_event_to_tracer(tracer, end)

    assert len(tracer.get_nested_steps()) == 1
    assert tracer.get_token_usage() == {"input_tokens": 0, "output_tokens": 0, "total_cost": 0.0}


pytestmark = pytest.mark.ordinary
