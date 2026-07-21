"""Tests for shared exactly-once runtime-evidence finalization."""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW

from contextunity.router.cortex.router_chronos import RouterChronosDeadlineExceeded
from contextunity.router.cortex.task_dag import TaskDagLifecycleError
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
    TerminalTraceSnapshot,
)
from contextunity.router.modules.observability.runtime_run_recorder import (
    RuntimeRunRecorder,
)
from contextunity.router.service.mixins.execution import (
    runtime_evidence_finalizer,
    runtime_evidence_setup,
)
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    TerminalTracePersistenceError,
    finalize_runtime_evidence,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    RuntimeEvidenceSetup,
    get_active_run_recorder,
    setup_runtime_evidence,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.shield_check import ShieldCheckResult

RUN_ID = UUID("10000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("20000000-0000-4000-8000-000000000002")
GRAPH_ID = "project:project-1:graph-1"


def _runtime_setup() -> RuntimeEvidenceSetup:
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id=GRAPH_ID,
        run_id=RUN_ID,
        trace_id=TRACE_ID,
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )
    return RuntimeEvidenceSetup(
        metadata={},
        callbacks=[recorder],
        auto_tracer=recorder,
        run_recorder=recorder,
        context_token=None,
    )


def _gate_off_setup() -> RuntimeEvidenceSetup:
    tracer = BrainAutoTracer()
    return RuntimeEvidenceSetup(
        metadata={},
        callbacks=[tracer],
        auto_tracer=tracer,
        run_recorder=None,
        context_token=None,
    )


def _token() -> ContextToken:
    return ContextToken(
        token_id="token-1",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )


async def _finalize(
    setup: RuntimeEvidenceSetup,
    *,
    failure: BaseException | None = None,
    last_user_msg: str = "",
    guard_result: ShieldCheckResult | None = None,
    metadata: ExecutionMetadata | None = None,
) -> TerminalTraceSnapshot | None:
    execution_metadata: ExecutionMetadata = metadata or {
        "project_id": "project-1",
        "graph_name": GRAPH_ID,
    }
    return await finalize_runtime_evidence(
        setup=setup,
        failure=failure,
        result={},
        token=_token(),
        tenant_id="tenant-1",
        params=ExecuteAgentPayload(agent_id=GRAPH_ID, input={}),
        metadata=execution_metadata,
        effective_user_id="user-1",
        graph_name=GRAPH_ID,
        wall_ms=1,
        last_user_msg=last_user_msg,
        guard_result=guard_result,
        execution_input={"metadata": execution_metadata},
    )


def _receipt(
    kwargs: dict[str, object],
    *,
    outcome: str = "created",
) -> TraceFinalizationReceipt:
    snapshot = kwargs.get("terminal_snapshot")
    assert isinstance(snapshot, TerminalTraceSnapshot)
    return {
        "trace_id": str(snapshot.identity.trace_id),
        "graph_run_id": str(snapshot.identity.run_id),
        "digest": "a" * 64,
        "outcome": "duplicate" if outcome == "duplicate" else "created",
    }


@pytest.mark.asyncio
async def test_brain_dependency_failure_keeps_snapshot_and_allows_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def failed_brain_trace(**kwargs: object) -> TraceFinalizationReceipt:
        calls.append(kwargs)
        if len(calls) == 1:
            raise RuntimeError("brain unavailable")
        return _receipt(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", failed_brain_trace)
    setup = _runtime_setup()

    first = await _finalize(setup)
    duplicate = await _finalize(setup)

    assert first is not None
    assert duplicate is not None
    assert duplicate is first
    assert len(calls) == 3
    assert calls[0]["terminal_snapshot"] is calls[1]["terminal_snapshot"]
    assert duplicate.terminal_status == "succeeded"


@pytest.mark.asyncio
async def test_success_closes_and_brain_deduplicates_repeated_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        calls.append(kwargs)
        return _receipt(kwargs, outcome="duplicate" if len(calls) > 1 else "created")

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    setup = _runtime_setup()

    first = await _finalize(setup)
    duplicate = await _finalize(setup)

    assert first is not None
    assert duplicate is first
    assert first.terminal_status == "succeeded"
    assert len(calls) == 2
    assert calls[0]["terminal_snapshot"] is first
    assert calls[1]["terminal_snapshot"] is first


@pytest.mark.asyncio
async def test_optional_export_failure_cannot_remove_durable_brain_trace(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        return _receipt(kwargs)

    def failed_export(*_args: object, **_kwargs: object) -> str:
        raise TimeoutError("RAW_EXPORTER_SENTINEL")

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    monkeypatch.setattr(
        runtime_evidence_finalizer,
        "export_terminal_trace_optional",
        failed_export,
    )

    snapshot = await _finalize(_runtime_setup())

    assert snapshot is not None
    assert snapshot.terminal_status == "succeeded"
    assert "RAW_EXPORTER_SENTINEL" not in caplog.text


@pytest.mark.asyncio
async def test_gate_off_uses_the_unchanged_baseline_trace_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def fake_log(**kwargs: object) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    setup = _gate_off_setup()
    failure = RuntimeError("baseline graph failure")

    snapshot = await _finalize(setup, failure=failure)

    assert snapshot is None
    assert len(calls) == 1
    assert calls[0]["auto_tracer"] is setup.auto_tracer
    assert calls[0]["error"] == "execution_error"
    assert "terminal_snapshot" not in calls[0]


@pytest.mark.asyncio
async def test_cancellation_is_typed_without_raw_exception_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        calls.append(kwargs)
        return _receipt(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)

    snapshot = await _finalize(
        _runtime_setup(),
        failure=asyncio.CancelledError("raw cancellation detail"),
    )

    assert snapshot is not None
    assert snapshot.terminal_status == "cancelled"
    assert snapshot.terminal_reason.value == "cancelled"
    assert calls[0]["error"] == "cancelled"
    assert "raw cancellation detail" not in repr(snapshot)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected_reason"),
    (
        (RouterChronosDeadlineExceeded(), "budget_exhausted"),
        (SecurityError("denied"), "blocked"),
        (TaskDagLifecycleError("invalid contribution"), "blocked"),
    ),
)
async def test_closed_control_failures_project_terminal_reasons(
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
    expected_reason: str,
) -> None:
    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        return _receipt(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    snapshot = await _finalize(_runtime_setup(), failure=failure)

    assert snapshot is not None
    assert snapshot.terminal_status == "failed"
    assert snapshot.terminal_reason.value == expected_reason


@pytest.mark.asyncio
async def test_dependency_failure_does_not_reopen_but_retries_terminal_persistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    async def failing_log(**kwargs: object) -> None:
        nonlocal attempts
        _ = kwargs
        attempts += 1
        raise RuntimeError("brain unavailable")

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", failing_log)
    setup = _runtime_setup()

    with pytest.raises(TerminalTracePersistenceError) as first_error:
        await _finalize(setup, failure=RuntimeError("graph failed"))
    with pytest.raises(TerminalTracePersistenceError):
        await _finalize(setup, failure=RuntimeError("graph failed"))

    assert first_error.value.details["terminal_reason"] == "failed"
    assert first_error.value.details["terminal_status"] == "failed"
    assert attempts == 4


@pytest.mark.asyncio
async def test_dependency_cancellation_does_not_mask_primary_and_resets_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = runtime_evidence_setup.get_core_config().model_copy(
        update={"runtime_evidence_v1": True}
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = runtime_evidence_setup.BrainAutoTracer()
    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id=GRAPH_ID,
        trace_id=TRACE_ID,
        project_config={"project_id": "project-1", "registration_hash": "c" * 64},
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )
    primary = RuntimeError("primary graph failure")

    async def cancelled_log(**kwargs: object) -> None:
        _ = kwargs
        raise asyncio.CancelledError("persistence cancelled")

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", cancelled_log)
    assert get_active_run_recorder() is setup.run_recorder

    with pytest.raises(TerminalTracePersistenceError) as error:
        await _finalize(setup, failure=primary)

    assert error.value.details["terminal_reason"] == "failed"
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
async def test_dependency_cancellation_propagates_after_success_and_resets_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = runtime_evidence_setup.get_core_config().model_copy(
        update={"runtime_evidence_v1": True}
    )
    monkeypatch.setattr(runtime_evidence_setup, "get_core_config", lambda: config)
    tracer = runtime_evidence_setup.BrainAutoTracer()
    setup = setup_runtime_evidence(
        token=_token(),
        tenant_id="tenant-1",
        graph_id=GRAPH_ID,
        trace_id=TRACE_ID,
        project_config={"project_id": "project-1", "registration_hash": "c" * 64},
        metadata={},
        callbacks=[tracer],
        baseline_tracer=tracer,
    )

    async def cancelled_log(**kwargs: object) -> None:
        _ = kwargs
        raise asyncio.CancelledError("persistence cancelled")

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", cancelled_log)

    with pytest.raises(TerminalTracePersistenceError) as error:
        await _finalize(setup)

    assert error.value.details["terminal_reason"] == "verified_success"
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw_prompt",
    [
        "Patient Oleksii lives at 10 Main Street and has HIV.",
        "Call me at +380 67 123 45 67",
        "Alice has diabetes",
        "arbitrary free-form user content",
    ],
)
async def test_user_prompt_preview_is_default_deny(
    monkeypatch: pytest.MonkeyPatch,
    raw_prompt: str,
) -> None:
    calls: list[dict[str, object]] = []

    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        calls.append(kwargs)
        return _receipt(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    snapshot = await _finalize(_runtime_setup(), last_user_msg=raw_prompt)

    assert snapshot is not None
    assert snapshot.prompt_evidence[0].redacted_preview == USER_PROMPT_REDACTED_PREVIEW
    assert raw_prompt not in repr(snapshot)


@pytest.mark.asyncio
async def test_terminal_codes_use_only_trusted_token_and_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_log(**kwargs: object) -> TraceFinalizationReceipt:
        return _receipt(kwargs)

    monkeypatch.setattr(runtime_evidence_finalizer, "log_execution_trace", fake_log)
    spoofed: ExecutionMetadata = {
        "project_id": "project-1",
        "graph_name": GRAPH_ID,
        "_inner_provenance": ["caller:spoof"],
        "security_flags": {"caller": "spoof"},
    }
    snapshot = await _finalize(
        _runtime_setup(),
        guard_result=ShieldCheckResult(blocked=False, mode="shield"),
        metadata=spoofed,
    )

    assert snapshot is not None
    assert snapshot.provenance == ("router:secured-execution", "auth:verified-token")
    assert snapshot.security_flags == ("auth:verified", "shield:allowed")
    assert "spoof" not in repr(snapshot)
