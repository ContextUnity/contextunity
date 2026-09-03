"""Public callback token-delta regressions."""

from __future__ import annotations

import uuid

import pytest

from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer


async def _complete_chain(
    tracer: BrainAutoTracer, run_id: uuid.UUID, outputs: dict[str, object]
) -> None:
    await tracer.on_chain_start({"name": "planner"}, {}, run_id=run_id)
    await tracer.on_chain_end(outputs, run_id=run_id)


@pytest.mark.asyncio
async def test_chain_callbacks_project_first_token_total() -> None:
    tracer = BrainAutoTracer()
    await _complete_chain(
        tracer,
        uuid.uuid4(),
        {"_token_usage": {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.005}},
    )
    assert tracer.get_token_usage() == {
        "input_tokens": 100,
        "output_tokens": 50,
        "total_cost": 0.005,
    }


@pytest.mark.asyncio
async def test_chain_callbacks_project_only_the_second_cumulative_delta() -> None:
    tracer = BrainAutoTracer()
    await _complete_chain(
        tracer,
        uuid.uuid4(),
        {"_token_usage": {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.005}},
    )
    await _complete_chain(
        tracer,
        uuid.uuid4(),
        {"_token_usage": {"input_tokens": 200, "output_tokens": 100, "total_cost": 0.015}},
    )
    assert tracer.get_token_usage() == {
        "input_tokens": 200,
        "output_tokens": 100,
        "total_cost": 0.015,
    }


pytestmark = pytest.mark.ordinary
