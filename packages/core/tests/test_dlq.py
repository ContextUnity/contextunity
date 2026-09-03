"""DLQ-0: DebugBus-unavailable events must persist, replay in order, and clear."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.passbyref import ReferenceMissingError, to_debugbus_event
from pydantic import ValidationError


def _missing_ref(*, memory_ref: str) -> ReferenceMissingError:
    return ReferenceMissingError(
        "ref not found",
        ref_kind="blackboard",
        memory_ref=memory_ref,
        tenant_id="tenant-a",
    )


@pytest.mark.asyncio
async def test_replay_on_missing_file_yields_nothing(tmp_path: Path) -> None:
    writer = LocalFileDlqWriter(tmp_path / "never-written.jsonl")

    replayed = [item async for item in writer.replay()]

    assert replayed == []


@pytest.mark.asyncio
async def test_passbyref_error_is_replayable_end_to_end(tmp_path: Path) -> None:
    path = tmp_path / "spool" / "dlq0.jsonl"
    writer = LocalFileDlqWriter(path)
    first = to_debugbus_event(
        _missing_ref(memory_ref="abc-123"),
        service="ContextRouter",
        graph_run_id="run-1",
        trace_id="trace-1",
    )
    second = to_debugbus_event(
        _missing_ref(memory_ref="def-456"),
        service="ContextWorker",
        graph_run_id="run-2",
    )

    await writer.write(first)
    path.write_text(path.read_text(encoding="utf-8") + "[1]\n\n", encoding="utf-8")
    await writer.write(second)

    assert [item async for item in writer.replay()] == [first, second]

    await writer.clear()
    assert not path.exists()
    assert [item async for item in writer.replay()] == []

    await writer.clear()
    await writer.write(first)
    assert [item async for item in writer.replay()] == [first]

    path.write_text("not-json\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        _ = [item async for item in writer.replay()]
