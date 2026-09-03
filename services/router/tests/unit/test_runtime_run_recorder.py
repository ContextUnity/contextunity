"""Tests for the single callback/recorder migration adapter."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
    TerminalReason,
)
from contextunity.router.modules.observability.run_recorder_port import RunRecorder
from contextunity.router.modules.observability.runtime_run_recorder import (
    RuntimeRunRecorder,
)

RUN_ID = UUID("10000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("20000000-0000-4000-8000-000000000002")


def _recorder() -> RuntimeRunRecorder:
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=RUN_ID,
        trace_id=TRACE_ID,
    )
    return RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )


@pytest.mark.asyncio
async def test_langchain_callbacks_project_control_and_terminal_evidence() -> None:
    recorder = _recorder()
    port: RunRecorder = recorder
    node_run_id = uuid4()
    tool_run_id = uuid4()

    assert isinstance(recorder, RunRecorder)
    assert port is recorder
    await recorder.on_chain_start(
        {"name": "planner"},
        {},
        run_id=node_run_id,
    )
    await recorder.on_tool_start(
        {"name": "search"},
        "raw query must not enter control evidence",
        run_id=tool_run_id,
        parent_run_id=node_run_id,
    )
    await recorder.on_tool_end(
        "raw result must not enter control evidence",
        run_id=tool_run_id,
        parent_run_id=node_run_id,
    )
    await recorder.on_chain_end(
        {},
        run_id=node_run_id,
    )

    snapshot = recorder.control_snapshot()

    assert snapshot.node_attempts == 1
    assert snapshot.tool_attempts == 1
    assert snapshot.active_node_attempts == 0
    assert snapshot.active_tool_attempts == 0
    assert "raw query" not in repr(snapshot)
    assert "raw result" not in repr(snapshot)
    terminal = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )
    assert terminal.control_evidence == snapshot
    assert terminal.terminal_status == "succeeded"
    assert "raw query" not in repr(terminal)
    assert "raw result" not in repr(terminal)


@pytest.mark.asyncio
async def test_root_graph_callback_records_a_cycle_without_a_second_attempt() -> None:
    recorder = _recorder()
    graph_run_id = uuid4()

    await recorder.on_chain_start(
        {"name": "LangGraph"},
        {},
        run_id=graph_run_id,
    )
    await recorder.on_chain_end({}, run_id=graph_run_id)

    snapshot = recorder.control_snapshot()
    assert snapshot.graph_cycles == 1
    assert len(snapshot.graph_cycle_refs) == 1
    assert snapshot.graph_cycle_refs[0].cycle_id == graph_run_id
    assert snapshot.node_attempts == 0


@pytest.mark.asyncio
async def test_chat_model_uses_langchain_llm_terminal_callbacks() -> None:
    recorder = _recorder()
    model_run_id = uuid4()

    await recorder.on_chat_model_start(
        {"name": "chat-model"},
        [],
        run_id=model_run_id,
    )
    await recorder.on_llm_end(object(), run_id=model_run_id)

    snapshot = recorder.control_snapshot()
    assert snapshot.model_attempts == 1
    assert snapshot.active_model_attempts == 0
    assert snapshot.failed_model_attempts == 0


@pytest.mark.asyncio
async def test_terminal_evidence_captures_exact_system_prompt_identity_without_content() -> None:
    recorder = _recorder()
    model_run_id = uuid4()

    await recorder.on_chat_model_start(
        {"name": "chat-model"},
        [],
        run_id=model_run_id,
        invocation_params={
            "prompt_ref": "src/prompts.py::SYSTEM",
            "prompt_version": "deadbeef",
        },
    )
    await recorder.on_llm_end(object(), run_id=model_run_id)
    terminal = recorder.close(
        terminal_status="succeeded",
        terminal_reason=TerminalReason.VERIFIED_SUCCESS,
    )

    assert len(terminal.prompt_evidence) == 1
    evidence = terminal.prompt_evidence[0]
    assert evidence.role == "system"
    assert evidence.prompt_ref == "src/prompts.py::SYSTEM"
    assert evidence.prompt_version == "deadbeef"
    assert evidence.redacted_preview == ""
    assert "prompt content" not in repr(terminal)


@pytest.mark.asyncio
async def test_non_chat_model_error_terminalizes_the_named_attempt() -> None:
    recorder = _recorder()
    model_run_id = uuid4()

    await recorder.on_llm_start(
        {"name": "completion-model"},
        ["raw prompt must not enter control evidence"],
        run_id=model_run_id,
    )
    await recorder.on_llm_error(
        RuntimeError("raw provider error must not enter control evidence"),
        run_id=model_run_id,
    )

    snapshot = recorder.control_snapshot()
    assert snapshot.model_attempts == 1
    assert snapshot.active_model_attempts == 0
    assert snapshot.failed_model_attempts == 1
    assert "raw prompt" not in repr(snapshot)
    assert "raw provider error" not in repr(snapshot)


@pytest.mark.asyncio
async def test_chat_model_llm_error_projects_failed_terminal_evidence() -> None:
    recorder = _recorder()
    model_run_id = uuid4()

    await recorder.on_chat_model_start(
        {"name": "chat-model"},
        [],
        run_id=model_run_id,
    )
    await recorder.on_llm_error(RuntimeError("provider failure"), run_id=model_run_id)

    snapshot = recorder.control_snapshot()
    terminal = recorder.close(
        terminal_status="failed",
        terminal_reason=TerminalReason.FAILED,
    )

    assert snapshot.model_attempts == 1
    assert snapshot.active_model_attempts == 0
    assert snapshot.failed_model_attempts == 1
    assert terminal.control_evidence == snapshot
    assert terminal.terminal_status == "failed"
    assert terminal.terminal_reason is TerminalReason.FAILED
    assert "provider failure" not in repr(terminal)


@pytest.mark.asyncio
async def test_task_dag_callbacks_link_nested_tool_to_secured_node_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    recorder = _recorder()
    secured_attempt_id = uuid4()
    tool_run_id = uuid4()
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(
        runtime_evidence_setup,
        "get_active_secured_node_attempt",
        lambda: secured_attempt_id,
    )

    await recorder.on_tool_start(
        {"name": "search"},
        "raw query",
        run_id=tool_run_id,
        parent_run_id=uuid4(),
    )

    assert recorder.control_snapshot().tool_attempts == 1


@pytest.mark.asyncio
async def test_task_dag_callbacks_link_nested_model_to_secured_node_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    recorder = _recorder()
    secured_attempt_id = uuid4()
    model_run_id = uuid4()
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(
        runtime_evidence_setup,
        "get_active_secured_node_attempt",
        lambda: secured_attempt_id,
    )

    await recorder.on_chat_model_start(
        {"name": "chat-model"},
        [],
        run_id=model_run_id,
        parent_run_id=uuid4(),
    )

    assert recorder.control_snapshot().model_attempts == 1


def test_cancel_close_terminalizes_active_attempt() -> None:
    recorder = _recorder()
    node_run_id = uuid4()
    recorder.record_node_start(node_run_id, node_name="planner")

    terminal = recorder.close(
        terminal_status="cancelled",
        terminal_reason=TerminalReason.CANCELLED,
    )

    assert terminal.control_evidence.active_node_attempts == 0
    assert terminal.control_evidence.failed_node_attempts == 1
    assert terminal.terminal_status == "cancelled"


def test_named_model_accounting_is_bounded_in_control_snapshot() -> None:
    recorder = _recorder()
    model_run_id = uuid4()

    recorder.record_model_start(model_run_id, operation_name="generate")
    recorder.record_model_end(
        model_run_id,
        status="succeeded",
        input_tokens=12,
        output_tokens=5,
        cost_micros=20,
    )

    snapshot = recorder.control_snapshot()
    assert snapshot.model_attempts == 1
    assert snapshot.input_tokens == 12
    assert snapshot.output_tokens == 5
    assert snapshot.cost_micros == 20


pytestmark = pytest.mark.ordinary
