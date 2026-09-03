"""Public telemetry emission regressions."""

from __future__ import annotations

import pytest

from contextunity.router.cortex.compiler.node_executors import telemetry
from contextunity.router.cortex.compiler.node_executors.telemetry import tool_telemetry
from contextunity.router.cortex.types import require_graph_state


@pytest.mark.asyncio
async def test_tool_event_contains_only_bounded_digests_not_raw_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[dict[str, object]] = []

    def capture_event(name: str, payload: dict[str, object]) -> None:
        _ = name
        events.append(payload)

    monkeypatch.setattr(telemetry, "dispatch_custom_event", capture_event)

    async def execute() -> dict[str, str]:
        return {"secret_result": "result-secret-sentinel"}

    result = await tool_telemetry(
        node_name="node-a",
        tool_binding="platform:test",
        tool_kind="platform",
        node_meta={},
        state=require_graph_state({}),
        execute_fn=execute,
        tool_args={"secret_arg": "arg-secret-sentinel"},
    )

    assert result == {"secret_result": "result-secret-sentinel"}
    serialized = repr(events)
    assert "arg-secret-sentinel" not in serialized
    assert "result-secret-sentinel" not in serialized
    assert "digest" in serialized


pytestmark = pytest.mark.ordinary
