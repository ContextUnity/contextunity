"""Trace/UDB evidence for the shared Memory Synthesis runtime."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from json import dumps
from typing import Literal
from uuid import UUID

import pytest
from contextunity.core.sdk.conversation import ConversationRecord
from contextunity.core.sdk.payload import get_json_dict, get_str, get_str_list
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import TerminalTraceWire
from contextunity.core.types import JsonDict
from contextunity.core.udb import DebugCase, FaultOccurrence
from contextunity.worker.jobs.memory_synthesis import (
    MemorySynthesisRequest,
    run_memory_synthesis,
    run_memory_synthesis_activity,
)
from contextunity.worker.jobs.workflow_dispatch import run_registered_workflow

from .memory_synthesis_helpers import (
    FakeBrain,
    FakeDlq,
    configure_memory_synthesis_env,
    conversation_record,
    reset_memory_synthesis_env,
)


class ObservableBrain(FakeBrain):
    """Synthesis fake that records the real Trace/UDB SDK contract calls."""

    def __init__(
        self,
        conversation_records: list[ConversationRecord],
        *,
        fail_trace_attempts: int = 0,
        fail_udb_attempts: int = 0,
        trace_outcome: Literal["created", "duplicate"] = "created",
        fail_get: bool = False,
        conversation_record_total: int | None = None,
    ) -> None:
        super().__init__(
            conversation_records,
            fail_get=fail_get,
            conversation_record_total=conversation_record_total,
        )
        self.fail_trace_attempts = fail_trace_attempts
        self.fail_udb_attempts = fail_udb_attempts
        self.trace_outcome: Literal["created", "duplicate"] = trace_outcome
        self.trace_attempts = 0
        self.udb_attempts = 0
        self.terminal_traces: list[TerminalTraceWire] = []
        self.fault_occurrences: list[FaultOccurrence] = []

    async def finalize_execution_trace(self, *, terminal_trace: TerminalTraceWire) -> TraceFinalizationReceipt:
        self.trace_attempts += 1
        if self.trace_attempts <= self.fail_trace_attempts:
            raise ConnectionError("trace backend unavailable with secret=[REDACTED:API key param]")
        self.terminal_traces.append(terminal_trace)
        outcome: Literal["created", "duplicate"] = "duplicate" if self.trace_outcome == "duplicate" else "created"
        return TraceFinalizationReceipt(
            trace_id=terminal_trace["trace_id"],
            graph_run_id=terminal_trace["graph_run_id"],
            digest=terminal_trace["digest"],
            outcome=outcome,
        )

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        self.udb_attempts += 1
        if self.udb_attempts <= self.fail_udb_attempts:
            raise ConnectionError("udb backend unavailable with token=[REDACTED:API key param]")
        self.fault_occurrences.append(occurrence)
        return DebugCase(
            case_id=occurrence.occurrence_id,
            tenant_id=occurrence.tenant_id,
            fingerprint_version=occurrence.fingerprint_version,
            fingerprint=occurrence.fingerprint,
            fault_class=occurrence.fault_class,
            operation_kind=occurrence.operation_kind,
            policy_version=occurrence.policy_version,
            comparison_key=occurrence.comparison_key,
            state="open",
            fault_count=1,
            success_count=0,
            q_error=2 / 3,
            case_revision=1,
            first_occurred_at=occurrence.occurred_at,
            last_occurred_at=occurrence.occurred_at,
        )


class FailingDlq(FakeDlq):
    """DLQ fallback that fails after a bounded number of successful writes."""

    def __init__(self, *, successful_writes: int = 0) -> None:
        super().__init__()
        self.successful_writes = successful_writes
        self.write_attempts = 0

    async def write(self, event: JsonDict) -> None:
        self.write_attempts += 1
        if self.write_attempts > self.successful_writes:
            raise OSError("dlq unavailable with secret=[REDACTED:API key param]")
        await super().write(event)


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    yield
    reset_memory_synthesis_env()


_AUTOUSE_FIXTURES = (_reset,)


def _enable_observability(monkeypatch: pytest.MonkeyPatch) -> None:
    configure_memory_synthesis_env(monkeypatch, tenants="acme")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_OBSERVABILITY_ENABLED", "true")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_UDB_ENABLED", "true")
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_OBSERVER_MAX_ATTEMPTS", "2")
    reset_memory_synthesis_env()


@pytest.mark.asyncio
async def test_success_persists_one_bounded_trace_without_udb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([conversation_record("trace-success")])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "created"
    assert result.evidence.fault_occurrence_id is None
    assert len(brain.terminal_traces) == 1
    assert brain.fault_occurrences == []

    trace = brain.terminal_traces[0]
    assert trace["terminal_status"] == "succeeded"
    assert trace["tenant_id"] == "acme"
    assert trace["project_id"] == "contextworker"
    assert trace["graph_run_id"] == result.run_id
    step_names = [step["name"] for step in trace["steps"]]
    assert step_names == [
        "memory-synthesis.run-started",
        "memory-synthesis.embedding-preflight",
        "memory-synthesis.conversation-history-query",
        "memory-synthesis.policy-redaction",
        "memory-synthesis.braincell-persistence",
        "memory-synthesis.synapse-q-update",
        "memory-synthesis.conversation-retention",
        "memory-synthesis.blackboard-prune",
    ]
    wire = dumps(trace, sort_keys=True)
    assert "old conversation record" not in wire
    assert "trace-success" not in wire


@pytest.mark.asyncio
async def test_duplicate_trace_receipt_is_projected_without_fault_or_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([], trace_outcome="duplicate")
    dlq = FakeDlq()

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", dry_run=True),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "completed"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "duplicate"
    assert result.evidence.fault_occurrence_id is None
    assert len(brain.terminal_traces) == 1
    assert brain.fault_occurrences == []
    assert dlq.events == []


@pytest.mark.asyncio
async def test_threshold_skip_is_successful_trace_without_udb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "threshold")
    reset_memory_synthesis_env()
    brain = ObservableBrain([], conversation_record_total=0)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", trigger_mode="threshold"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "skipped"
    assert result.reason == "threshold_not_reached"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "created"
    assert result.evidence.fault_occurrence_id is None
    assert brain.fault_occurrences == []
    trace = brain.terminal_traces[0]
    assert trace["terminal_status"] == "succeeded"
    assert trace["terminal_reason"] == "verified_success"
    assert [step["name"] for step in trace["steps"]] == [
        "memory-synthesis.run-started",
        "memory-synthesis.embedding-preflight",
        "memory-synthesis.conversation-history-stats",
    ]


@pytest.mark.asyncio
async def test_failed_run_reports_one_linked_fault_and_failed_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([], fail_get=True)
    dlq = FakeDlq()

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "failed"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "created"
    assert result.evidence.fault_occurrence_id is not None
    occurrence = brain.fault_occurrences[0]
    assert str(occurrence.occurrence_id) == str(result.evidence.fault_occurrence_id)
    assert str(occurrence.trace_id) == str(result.evidence.run.trace_id)
    assert str(occurrence.graph_run_id) == result.run_id
    assert occurrence.operation_kind == "memory_synthesis"
    assert occurrence.fault_code == "memory_synthesis.run_failed"

    trace = brain.terminal_traces[0]
    assert trace["terminal_status"] == "failed"
    assert trace["terminal_reason"] == "failed"
    control = get_json_dict(trace, "control_evidence")
    assert str(occurrence.occurrence_id) in get_str_list(control, "fault_refs")
    wire = dumps(trace, sort_keys=True) + occurrence.model_dump_json()
    assert "brain unavailable" not in wire
    assert "do-not-copy" not in wire


@pytest.mark.asyncio
async def test_observer_gate_off_preserves_domain_behavior_without_side_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_memory_synthesis_env(monkeypatch, tenants="acme")
    brain = ObservableBrain([conversation_record("gate-off")])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.evidence is None
    assert brain.terminal_traces == []
    assert brain.fault_occurrences == []


@pytest.mark.asyncio
async def test_trace_and_udb_retries_reuse_exact_idempotent_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([], fail_get=True, fail_trace_attempts=1, fail_udb_attempts=1)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "failed"
    assert brain.trace_attempts == 2
    assert brain.udb_attempts == 2
    assert len(brain.terminal_traces) == 1
    assert len(brain.fault_occurrences) == 1
    assert result.evidence is not None
    assert UUID(result.run_id) == result.evidence.run.run_id


@pytest.mark.asyncio
async def test_udb_outage_keeps_failed_trace_and_writes_only_safe_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([], fail_get=True, fail_udb_attempts=2)
    dlq = FakeDlq()

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "failed"
    assert result.evidence is not None
    assert result.evidence.fault_occurrence_id is None
    control = get_json_dict(brain.terminal_traces[0], "control_evidence")
    assert get_str_list(control, "fault_refs") == []
    assert get_str(dlq.events[-1], "error_code") == "memory_synthesis.report_fault_occurrence_failed"
    assert "do-not-copy" not in dumps(dlq.events[-1], sort_keys=True)


@pytest.mark.asyncio
async def test_udb_and_dlq_outage_cannot_prevent_terminal_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    mismatched = conversation_record("wrong-tenant").model_copy(update={"tenant_id": "beta"})
    brain = ObservableBrain([mismatched], fail_udb_attempts=2)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FailingDlq(successful_writes=1),
    )

    assert result.status == "rejected"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "created"
    assert result.evidence.fault_occurrence_id is None
    assert len(brain.terminal_traces) == 1


@pytest.mark.asyncio
async def test_trace_and_dlq_outage_returns_degraded_domain_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([], fail_trace_attempts=2)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", dry_run=True),
        brain=brain,
        dlq_writer=FailingDlq(),
    )

    assert result.status == "partial_failure"
    assert result.reason == "trace_persistence_failed"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "unavailable"
    assert result.evidence.fault_occurrence_id is not None


@pytest.mark.asyncio
async def test_provenance_tenant_mismatch_fails_closed_before_memory_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    mismatched = conversation_record("wrong-tenant").model_copy(update={"tenant_id": "beta"})
    brain = ObservableBrain([mismatched])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "rejected"
    assert result.reason == "conversation_provenance_mismatch"
    assert brain.upserts == []
    assert brain.fault_occurrences[0].fault_code == "memory_synthesis.run_rejected"
    wire = dumps(brain.terminal_traces[0], sort_keys=True)
    assert "wrong-tenant" not in wire
    assert '"beta"' not in wire


@pytest.mark.asyncio
async def test_policy_redaction_never_projects_candidate_content_to_trace_or_udb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    record = conversation_record(
        "pii",
        metadata={
            "synthesis_candidates": [
                {
                    "fact_key": "contact",
                    "content": "private.person@example.com",
                    "confidence": 0.9,
                }
            ]
        },
    )
    brain = ObservableBrain([record])

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", dry_run=True),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert result.rejected_candidates == 1
    assert brain.fault_occurrences == []
    wire = dumps(brain.terminal_traces[0], sort_keys=True)
    assert "private.person@example.com" not in wire
    assert "contact" not in wire
    assert "memory-synthesis.policy-redaction" in wire


@pytest.mark.asyncio
async def test_path_l_and_temporal_activity_emit_equivalent_observer_semantics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)

    class OwnedObservableBrain(ObservableBrain):
        async def close(self) -> None:
            return None

    path_l_brain = OwnedObservableBrain([conversation_record("path-l")])
    path_t_brain = OwnedObservableBrain([conversation_record("path-t")])
    brains = [path_l_brain, path_t_brain]

    def create_client(*, host: str, allowed_tenants: Iterable[str]) -> OwnedObservableBrain:
        _ = (host, allowed_tenants)
        return brains.pop(0)

    monkeypatch.setattr(
        "contextunity.worker.jobs.memory_synthesis_runtime.create_brain_client",
        create_client,
    )
    request = MemorySynthesisRequest(tenant_id="acme")

    path_l = await run_registered_workflow(
        "MemorySynthesisWorkflow",
        [request.model_dump(mode="json")],
        tenant_id="acme",
    )
    path_t = await run_memory_synthesis_activity(request)

    assert path_l["status"] == path_t["status"] == "completed"
    path_l_trace = path_l_brain.terminal_traces[0]
    path_t_trace = path_t_brain.terminal_traces[0]
    assert [step["name"] for step in path_l_trace["steps"]] == [step["name"] for step in path_t_trace["steps"]]
    assert [step["status"] for step in path_l_trace["steps"]] == [step["status"] for step in path_t_trace["steps"]]
    assert path_l_trace["terminal_status"] == path_t_trace["terminal_status"]
    path_l_control = get_json_dict(path_l_trace, "control_evidence")
    path_t_control = get_json_dict(path_t_trace, "control_evidence")
    assert path_l_control.get("node_attempts") == path_t_control.get("node_attempts")


@pytest.mark.asyncio
async def test_trace_outage_marks_success_degraded_and_reports_safe_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enable_observability(monkeypatch)
    brain = ObservableBrain([conversation_record("trace-outage")], fail_trace_attempts=2)
    dlq = FakeDlq()

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        brain=brain,
        dlq_writer=dlq,
    )

    assert result.status == "partial_failure"
    assert result.reason == "trace_persistence_failed"
    assert result.evidence is not None
    assert result.evidence.trace_outcome == "unavailable"
    assert result.evidence.fault_occurrence_id is not None
    assert brain.fault_occurrences[-1].fault_code == "memory_synthesis.trace_unavailable"
    assert get_str(dlq.events[-1], "error_code") == "memory_synthesis.trace_finalization_failed"
    assert "do-not-copy" not in dumps(dlq.events[-1], sort_keys=True)
