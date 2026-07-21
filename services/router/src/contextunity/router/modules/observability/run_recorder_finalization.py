"""Terminal close behavior for the bounded in-memory run recorder."""

from __future__ import annotations

from _thread import LockType
from uuid import UUID

from contextunity.router.modules.observability.run_evidence import (
    ControlEvidenceSnapshot,
    CorrelationContext,
    ExecutionIdentity,
    PromptEvidence,
    TerminalReason,
    TerminalTraceSnapshot,
    validate_evidence_total,
    validate_terminal_outcome,
)
from contextunity.router.modules.observability.run_recorder_port import TerminalStatus
from contextunity.router.modules.observability.run_recorder_state import (
    AttemptState,
    build_terminal_snapshot,
    require_terminal_reason,
    validate_status,
)


class RunRecorderFinalizationMixin:
    """Close a recorder once while keeping Brain out of mutable run state."""

    _lock: LockType
    _identity: ExecutionIdentity
    _correlation: CorrelationContext
    _attempts: list[AttemptState]
    _active_nodes: set[UUID]
    _active_models: set[UUID]
    _active_tools: set[UUID]
    _failed_node_attempts: int
    _failed_model_attempts: int
    _failed_tool_attempts: int
    _terminal_snapshot: TerminalTraceSnapshot | None

    def _snapshot_locked(self) -> ControlEvidenceSnapshot:
        raise NotImplementedError

    def close(
        self,
        *,
        terminal_status: TerminalStatus,
        terminal_reason: TerminalReason,
        duration_ms: int = 0,
        prompt_evidence: tuple[PromptEvidence, ...] = (),
        provenance: tuple[str, ...] = (),
        security_flags: tuple[str, ...] = (),
    ) -> TerminalTraceSnapshot:
        validate_status(terminal_status, field_name="terminal status")
        terminal_reason = require_terminal_reason(terminal_reason)
        validate_terminal_outcome(
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
        )
        with self._lock:
            if self._terminal_snapshot is not None:
                if (
                    self._terminal_snapshot.terminal_status == terminal_status
                    and self._terminal_snapshot.terminal_reason == terminal_reason
                ):
                    return self._terminal_snapshot
                raise ValueError("conflicting terminal close rejected")
            if self._active_nodes or self._active_models or self._active_tools:
                if terminal_status == "succeeded":
                    raise RuntimeError("cannot succeed run recorder with active attempts")
                self._failed_node_attempts = validate_evidence_total(
                    self._failed_node_attempts + len(self._active_nodes),
                    field_name="failed_node_attempts",
                )
                self._failed_model_attempts = validate_evidence_total(
                    self._failed_model_attempts + len(self._active_models),
                    field_name="failed_model_attempts",
                )
                self._failed_tool_attempts = validate_evidence_total(
                    self._failed_tool_attempts + len(self._active_tools),
                    field_name="failed_tool_attempts",
                )
                self._active_nodes.clear()
                self._active_models.clear()
                self._active_tools.clear()
                for attempt in self._attempts:
                    if attempt.status is None:
                        attempt.status = terminal_status
            control = self._snapshot_locked()
            self._terminal_snapshot = build_terminal_snapshot(
                identity=self._identity,
                correlation=self._correlation,
                attempts=self._attempts,
                control=control,
                terminal_status=terminal_status,
                terminal_reason=terminal_reason,
                duration_ms=duration_ms,
                prompt_evidence=prompt_evidence,
                provenance=provenance,
                security_flags=security_flags,
            )
            return self._terminal_snapshot


__all__ = ["RunRecorderFinalizationMixin"]
