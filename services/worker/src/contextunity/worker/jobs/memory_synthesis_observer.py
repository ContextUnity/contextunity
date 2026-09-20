"""Typed terminal Trace and UDB observer for Memory Synthesis.

The observer receives only closed lifecycle names, counts through the owning
result, and immutable refs. It never receives conversation or BrainCell content.
"""

from __future__ import annotations

from time import monotonic_ns
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core import get_contextunit_logger
from contextunity.core.dlq import DlqWriter
from contextunity.core.faults import UPSTREAM_FAULT
from contextunity.core.sdk.execution_trace import (
    TERMINAL_TRACE_SCHEMA_V1,
    terminal_trace_with_digest,
    validate_terminal_trace_content,
)
from contextunity.core.sdk.types import (
    TerminalTraceContentWire,
    TerminalTraceWire,
    TraceControlEvidenceWire,
    TraceStepWire,
    TraceUsageWire,
)
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.udb import FaultOccurrence, UdbComparisonKey, udb_fingerprint

from .memory_synthesis_contracts import (
    BrainSynthesisClient,
    MemorySynthesisEvidenceRefs,
    MemorySynthesisResult,
    MemorySynthesisRunRef,
    MemorySynthesisStepRef,
    SynthesisStepStatus,
    SynthesisTraceOutcome,
)
from .memory_synthesis_support import write_synthesis_dlq

_TRACE_AGENT = "contextworker"
_TRACE_GRAPH = "memory-synthesis"
_TRACE_PROVENANCE = "worker.memory-synthesis"
logger = get_contextunit_logger(__name__)


def _zero_usage() -> TraceUsageWire:
    return {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0}


class MemorySynthesisObserver:
    """One backend-neutral observer shared by PATH L and PATH T adapters."""

    def __init__(
        self,
        *,
        tenant_id: str,
        project_id: str,
        run_id: UUID,
        client: BrainSynthesisClient,
        udb_enabled: bool,
        max_attempts: int,
        max_steps: int,
    ) -> None:
        self._run = MemorySynthesisRunRef(
            tenant_id=tenant_id,
            run_id=run_id,
            trace_id=uuid5(
                NAMESPACE_URL,
                f"contextunity:memory-synthesis:{tenant_id}:{run_id}:trace",
            ),
        )
        self._project_id = project_id
        self._client = client
        self._udb_enabled = udb_enabled
        self._max_attempts = max_attempts
        self._max_steps = max_steps
        self._steps: list[MemorySynthesisStepRef] = []
        self._started_ns = monotonic_ns()
        self.record_step("memory-synthesis.run-started")

    @property
    def run_ref(self) -> MemorySynthesisRunRef:
        """Return the immutable run/trace correlation."""
        return self._run

    def record_step(
        self,
        name: str,
        *,
        status: SynthesisStepStatus = "succeeded",
        error_code: str | None = None,
    ) -> MemorySynthesisStepRef:
        """Append one closed raw-content-free lifecycle step."""
        if len(self._steps) >= self._max_steps:
            raise ValueError("memory synthesis trace step limit exceeded")
        sequence = len(self._steps)
        step = MemorySynthesisStepRef(
            step_id=uuid5(
                NAMESPACE_URL,
                f"contextunity:memory-synthesis:{self._run.tenant_id}:{self._run.run_id}:{sequence}:{name}",
            ),
            sequence=sequence,
            name=name,
            status=status,
            error_code=error_code,
        )
        self._steps.append(step)
        return step

    async def finalize(
        self,
        result: MemorySynthesisResult,
        *,
        writer: DlqWriter,
    ) -> MemorySynthesisResult:
        """Persist linked negative evidence then one immutable terminal Trace."""
        fault_occurrence_id: UUID | None = None
        extra_dlq_events = 0
        if self._udb_enabled and _is_negative(result):
            fault_occurrence_id, failed_delivery = await self._report_fault(
                fault_code=_result_fault_code(result),
                writer=writer,
            )
            extra_dlq_events += failed_delivery

        trace_outcome, trace_delivery_failed = await self._persist_trace(
            result=result,
            fault_occurrence_id=fault_occurrence_id,
            writer=writer,
        )
        extra_dlq_events += trace_delivery_failed

        terminal_result = result
        if trace_outcome == "unavailable" and not _is_negative(result):
            terminal_result = result.model_copy(
                update={
                    "status": "partial_failure",
                    "reason": "trace_persistence_failed",
                }
            )
            if self._udb_enabled:
                fault_occurrence_id, failed_delivery = await self._report_fault(
                    fault_code="memory_synthesis.trace_unavailable",
                    writer=writer,
                )
                extra_dlq_events += failed_delivery

        evidence = MemorySynthesisEvidenceRefs(
            run=self._run,
            steps=list(self._steps),
            trace_outcome=trace_outcome,
            fault_occurrence_id=fault_occurrence_id,
        )
        return terminal_result.model_copy(
            update={
                "dlq_events": terminal_result.dlq_events + extra_dlq_events,
                "evidence": evidence,
            }
        )

    async def _report_fault(
        self,
        *,
        fault_code: str,
        writer: DlqWriter,
    ) -> tuple[UUID | None, int]:
        occurrence = self._fault_occurrence(fault_code)
        last_error: Exception | None = None
        for _attempt in range(self._max_attempts):
            try:
                await self._client.report_fault_occurrence(occurrence)
                return occurrence.occurrence_id, 0
            except Exception as exc:
                last_error = exc
        if last_error is None:
            raise RuntimeError("memory synthesis UDB attempt budget was empty")
        written = await self._write_delivery_failure(
            writer=writer,
            exc=last_error,
            error_code="memory_synthesis.report_fault_occurrence_failed",
        )
        return None, int(written)

    def _fault_occurrence(self, fault_code: str) -> FaultOccurrence:
        comparison_key = UdbComparisonKey(
            tenant_id=self._run.tenant_id,
            operation_kind="memory_synthesis",
            subject_ref="memory-synthesis:run",
            capability_class="brain:memory-synthesis",
        )
        occurrence_id = uuid5(
            NAMESPACE_URL,
            f"contextunity:memory-synthesis:{self._run.tenant_id}:{self._run.run_id}:{fault_code}",
        )
        failed_step = next((step for step in reversed(self._steps) if step.status == "failed"), None)
        return FaultOccurrence(
            occurrence_id=occurrence_id,
            tenant_id=self._run.tenant_id,
            producer_id="worker:memory-synthesis",
            idempotency_key=str(occurrence_id),
            fingerprint_version="contextunity.udb-fingerprint/v1",
            fingerprint=udb_fingerprint(
                fault_code=fault_code,
                comparison_key=comparison_key,
            ),
            fault_class=UPSTREAM_FAULT,
            operation_kind="memory_synthesis",
            fault_code=fault_code,
            comparison_key=comparison_key,
            trace_id=self._run.trace_id,
            graph_run_id=self._run.run_id,
            step_id=failed_step.step_id if failed_step is not None else None,
        )

    async def _persist_trace(
        self,
        *,
        result: MemorySynthesisResult,
        fault_occurrence_id: UUID | None,
        writer: DlqWriter,
    ) -> tuple[SynthesisTraceOutcome, int]:
        wire = self._trace_wire(result, fault_occurrence_id=fault_occurrence_id)
        _ = validate_terminal_trace_content(wire)
        last_error: Exception | None = None
        for _attempt in range(self._max_attempts):
            try:
                receipt = await self._client.finalize_execution_trace(terminal_trace=wire)
                return receipt["outcome"], 0
            except Exception as exc:
                last_error = exc
        if last_error is None:
            raise RuntimeError("memory synthesis Trace attempt budget was empty")
        written = await self._write_delivery_failure(
            writer=writer,
            exc=last_error,
            error_code="memory_synthesis.trace_finalization_failed",
        )
        return "unavailable", int(written)

    async def _write_delivery_failure(
        self,
        *,
        writer: DlqWriter,
        exc: Exception,
        error_code: str,
    ) -> bool:
        """Write a redacted fallback without letting DLQ-0 replace Trace/domain authority."""
        try:
            await write_synthesis_dlq(
                writer,
                exc=exc,
                event_type="synthesis_observability_failed",
                error_code=error_code,
                tenant_id=self._run.tenant_id,
                run_id=str(self._run.run_id),
                retryable=True,
                fault_class=UPSTREAM_FAULT,
                metadata={"trace_id": str(self._run.trace_id)},
            )
        except Exception:
            logger.error(
                "Memory Synthesis observability fallback unavailable: code=%s tenant=%s run=%s trace=%s",
                error_code,
                self._run.tenant_id,
                self._run.run_id,
                self._run.trace_id,
            )
            return False
        return True

    def _trace_wire(
        self,
        result: MemorySynthesisResult,
        *,
        fault_occurrence_id: UUID | None,
    ) -> TerminalTraceWire:
        negative = _is_negative(result)
        steps: list[TraceStepWire] = []
        for step in self._steps:
            step_wire: TraceStepWire = {
                "sequence": step.sequence,
                "attempt_id": str(step.step_id),
                "kind": "node",
                "name": step.name,
                "status": step.status,
                "duration_ms": 0,
                "usage": _zero_usage(),
            }
            if step.error_code is not None:
                step_wire["error_code"] = step.error_code
            steps.append(step_wire)
        fault_refs = [str(fault_occurrence_id)] if fault_occurrence_id is not None else []
        control: TraceControlEvidenceWire = {
            "node_attempts": len(steps),
            "failed_node_attempts": sum(step.status == "failed" for step in self._steps),
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 0,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": fault_refs,
            "effect_receipt_refs": [],
            "effect_receipts": [],
            "fan_in_refs": [],
            "graph_cycle_refs": [],
            "chronos_decisions": [],
            "brain_reads": [],
        }
        content: TerminalTraceContentWire = {
            "schema_version": TERMINAL_TRACE_SCHEMA_V1,
            "trace_id": str(self._run.trace_id),
            "graph_run_id": str(self._run.run_id),
            "tenant_id": self._run.tenant_id,
            "agent_id": _TRACE_AGENT,
            "session_id": None,
            "user_id": None,
            "project_id": self._project_id,
            "graph_name": _TRACE_GRAPH,
            "source_scope_path": terminal_project_scope_path(
                tenant_id=self._run.tenant_id,
                project_id=self._project_id,
            ),
            "terminal_status": "failed" if negative else "succeeded",
            "terminal_reason": "failed" if negative else "verified_success",
            "duration_ms": max(0, (monotonic_ns() - self._started_ns) // 1_000_000),
            "steps": steps,
            "usage": _zero_usage(),
            "prompt_evidence": [],
            "provenance": [_TRACE_PROVENANCE],
            "security_flags": [],
            "control_evidence": control,
        }
        return terminal_trace_with_digest(content)


def _is_negative(result: MemorySynthesisResult) -> bool:
    return result.status in {"failed", "partial_failure", "rejected"}


def _result_fault_code(result: MemorySynthesisResult) -> str:
    if result.status == "partial_failure":
        return "memory_synthesis.run_degraded"
    if result.status == "rejected":
        return "memory_synthesis.run_rejected"
    return "memory_synthesis.run_failed"


__all__ = ["MemorySynthesisObserver"]
