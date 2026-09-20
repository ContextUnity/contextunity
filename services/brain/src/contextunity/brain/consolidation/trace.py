"""Pre-finalization Execution Trace recorder for Brain-owned consolidation runs."""

from __future__ import annotations

import logging
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from contextunity.core.consolidation import ConsolidationRun, ConsolidationRunStatus
from contextunity.core.sdk.consolidation_trace import consolidation_lifecycle_trace_steps
from contextunity.core.sdk.execution_trace import (
    TERMINAL_TRACE_SCHEMA_V1,
    terminal_trace_with_digest,
)
from contextunity.core.sdk.types import TerminalTraceContentWire
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.types import JsonDict

from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads.terminal_trace import validate_terminal_trace
from contextunity.brain.storage.protocols.lifecycle import LifecycleStorageProtocol

logger = logging.getLogger(__name__)

_TERMINAL_RUN_STATUSES: frozenset[ConsolidationRunStatus] = frozenset(
    {"gate_off", "no_change", "review_required", "failed", "committed", "projection_failed"}
)
_TerminalStatus = Literal["succeeded", "failed", "cancelled"]
_TerminalReason = Literal[
    "verified_success",
    "failed",
    "blocked",
    "budget_exhausted",
    "cancelled",
    "human_review_required",
    "replan_requested",
]


def _terminal_outcome(status: ConsolidationRunStatus) -> tuple[_TerminalStatus, _TerminalReason]:
    """Map a terminal Brain result to the existing immutable trace outcome contract."""
    if status == "failed":
        return "failed", "failed"
    if status == "review_required":
        return "failed", "human_review_required"
    return "succeeded", "verified_success"


def consolidation_terminal_trace(
    *,
    record: StoredConsolidationRun,
    run: ConsolidationRun,
) -> JsonDict | None:
    """Build one validated raw-content-free terminal wire before its first finalization."""
    lifecycle = run.lifecycle
    if lifecycle is None or run.status not in _TERMINAL_RUN_STATUSES:
        return None
    if (lifecycle.tenant_id, lifecycle.project_id) != (record.tenant_id, record.project_id):
        raise BrainValidationError("consolidation trace lifecycle owner is invalid")
    terminal_status, terminal_reason = _terminal_outcome(run.status)
    trace_id = uuid5(
        NAMESPACE_URL,
        f"contextunity:consolidation:{record.tenant_id}:{run.run_id}:terminal-trace",
    )
    content: TerminalTraceContentWire = {
        "schema_version": TERMINAL_TRACE_SCHEMA_V1,
        "trace_id": str(trace_id),
        "graph_run_id": str(run.run_id),
        "tenant_id": record.tenant_id,
        "agent_id": "contextbrain",
        "session_id": None,
        "user_id": record.user_id,
        "project_id": record.project_id,
        "source_scope_path": terminal_project_scope_path(
            tenant_id=record.tenant_id,
            project_id=record.project_id,
        ),
        "graph_name": "consolidation-cycle",
        "terminal_status": terminal_status,
        "terminal_reason": terminal_reason,
        "duration_ms": 0,
        "steps": consolidation_lifecycle_trace_steps(lifecycle),
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["brain.consolidation"],
        "security_flags": [],
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 0,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": [],
            "effect_receipt_refs": [],
            "effect_receipts": [],
            "fan_in_refs": [],
            "graph_cycle_refs": [],
            "chronos_decisions": [],
            "brain_reads": [],
        },
    }
    return validate_terminal_trace(terminal_trace_with_digest(content))


class ConsolidationTraceRecorder:
    """Finalize one new immutable trace only after the Brain run ledger succeeds."""

    def __init__(self, *, storage: LifecycleStorageProtocol) -> None:
        self._storage = storage

    async def record_terminal(
        self, *, record: StoredConsolidationRun, run: ConsolidationRun
    ) -> JsonDict | None:
        """Fail soft after ledger commit; never update a finalized trace."""
        terminal_trace = consolidation_terminal_trace(record=record, run=run)
        if terminal_trace is None:
            return None
        try:
            return await self._storage.finalize_execution_trace(terminal_trace=terminal_trace)
        except Exception:
            logger.warning("Consolidation terminal trace finalization failed")
            return None


__all__ = ("ConsolidationTraceRecorder", "consolidation_terminal_trace")
