"""Prompt-version propagation through public tracer callbacks."""

from __future__ import annotations

import uuid

import pytest
from langchain_core.messages import HumanMessage

from contextunity.router.cortex.events import BrainEvent
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.contracts import span_children


@pytest.mark.asyncio
async def test_chat_callback_records_prompt_version_metadata() -> None:
    tracer = BrainAutoTracer()
    run_id = uuid.uuid4()

    await tracer.on_chat_model_start(
        {"name": "inception/mercury-2"},
        [[HumanMessage(content="System prompt")]],
        run_id=run_id,
        metadata={"prompt_version": "cafebabe"},
    )

    assert tracer.get_nested_steps()[0]["prompt_version"] == "cafebabe"


@pytest.mark.asyncio
async def test_custom_brain_event_attaches_prompt_version_to_active_node() -> None:
    tracer = BrainAutoTracer()
    run_id = uuid.uuid4()
    await tracer.on_chain_start({"name": "planner"}, {}, run_id=run_id)
    await tracer.on_custom_event(
        "brain_event",
        {
            "event": BrainEvent(
                type="llm_start",
                node="planner",
                data={"prompt_version": "deadbeef"},
            )
        },
        run_id=run_id,
    )

    node = tracer.find_span_by_node("planner")
    assert node is not None
    assert span_children(node)[0]["prompt_version"] == "deadbeef"


pytestmark = pytest.mark.ordinary
