"""Public stream event replay and JSON sanitization regressions."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from contextunity.router.modules.observability.astream_tracer_replay import (
    replay_astream_event_to_tracer,
)
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.security import sanitize_for_struct


def test_sanitize_for_struct_handles_non_json_stream_values() -> None:
    raw: dict[str, object] = {
        "ts": datetime.now(timezone.utc),
        "amount": Decimal("3.14"),
        "id": uuid.uuid4(),
    }
    encoded = json.dumps(sanitize_for_struct(raw))
    decoded = json.loads(encoded)
    assert isinstance(decoded["ts"], str)
    assert decoded["amount"] == "3.14"
    assert isinstance(decoded["id"], str)


@pytest.mark.asyncio
async def test_replay_preserves_a_chain_with_non_json_input() -> None:
    tracer = BrainAutoTracer()
    run_id = uuid.uuid4()
    event: dict[str, object] = {
        "event": "on_chain_start",
        "name": "planner",
        "run_id": str(run_id),
        "parent_ids": [],
        "tags": [],
        "metadata": {},
        "data": {"input": {"ts": datetime.now(timezone.utc), "amount": Decimal("3.14")}},
    }

    await replay_astream_event_to_tracer(tracer, event)

    assert len(tracer.get_nested_steps()) == 1
    assert tracer.find_span_by_node("planner") is not None


pytestmark = pytest.mark.ordinary
