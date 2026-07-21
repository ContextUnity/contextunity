"""Closed in-GraphRun RouterChronos time and attempt enforcement.

RouterChronos is deliberately an ephemeral Router runtime projection.  It
resolves C0 ceilings once at secured execution ingress, records only bounded
control decisions through the shared RunRecorder, and never persists schedules
or creates a second workflow/scheduler authority.
"""

from __future__ import annotations

from collections.abc import Callable
from time import monotonic
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.exceptions import ContextUnityError

from contextunity.router.modules.observability.run_evidence import (
    ChronosDecision,
    ChronosDecisionKind,
)
from contextunity.router.modules.observability.run_recorder_port import RunRecorder


class RouterChronosError(ContextUnityError):
    """Base closed failure for an in-run RouterChronos control decision."""

    code = "ROUTER_CHRONOS_BLOCKED"
    message = "RouterChronos rejected new graph work"


class RouterChronosDeadlineExceeded(RouterChronosError):
    """The resolved GraphRun wall-time deadline has elapsed."""

    code = "ROUTER_CHRONOS_DEADLINE_EXCEEDED"
    message = "RouterChronos deadline expired before new graph work"


class RouterChronosAttemptBudgetExceeded(RouterChronosError):
    """The resolved GraphRun node-attempt budget has been exhausted."""

    code = "ROUTER_CHRONOS_ATTEMPT_BUDGET_EXHAUSTED"
    message = "RouterChronos node-attempt budget exhausted"


class RouterChronosCycleBudgetExceeded(RouterChronosError):
    """The resolved GraphRun graph-cycle budget has been exhausted."""

    code = "ROUTER_CHRONOS_CYCLE_BUDGET_EXHAUSTED"
    message = "RouterChronos graph-cycle budget exhausted"


class RouterChronos:
    """One resolved deadline/eligibility projection for one secured GraphRun."""

    def __init__(
        self,
        *,
        run_id: UUID,
        max_wall_time_seconds: float,
        max_node_attempts: int,
        max_graph_cycles: int,
        recorder: RunRecorder,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if max_wall_time_seconds <= 0:
            raise ValueError("RouterChronos max_wall_time_seconds must be positive")
        if max_node_attempts < 1:
            raise ValueError("RouterChronos max_node_attempts must be positive")
        if max_graph_cycles < 1:
            raise ValueError("RouterChronos max_graph_cycles must be positive")
        self._run_id = run_id
        self._recorder = recorder
        self._clock = clock
        self._started_at = clock()
        self._deadline_at = self._started_at + max_wall_time_seconds
        self._deadline_ms = int(max_wall_time_seconds * 1000)
        self._max_node_attempts = max_node_attempts
        self._max_graph_cycles = max_graph_cycles
        self._node_attempts = 0
        self._graph_cycles = 0
        self._seen_supersteps: set[int] = set()
        self._sequence = 0
        self._blocked_error: RouterChronosError | None = None
        self._record("run_started")
        self._record("schedule_eligible")

    def _elapsed_ms(self) -> int:
        return max(0, int((self._clock() - self._started_at) * 1000))

    def _record(self, kind: ChronosDecisionKind) -> None:
        self._recorder.record_chronos_decision(
            ChronosDecision(
                run_id=self._run_id,
                sequence=self._sequence,
                kind=kind,
                elapsed_ms=self._elapsed_ms(),
                deadline_ms=self._deadline_ms,
            )
        )
        self._sequence += 1

    def _raise_if_blocked(self) -> None:
        if self._blocked_error is not None:
            raise self._blocked_error

    def _block(self, *, kind: ChronosDecisionKind, error: RouterChronosError) -> None:
        if self._blocked_error is None:
            self._record(kind)
            self._blocked_error = error
        raise self._blocked_error

    def _require_before_deadline(self) -> None:
        self._raise_if_blocked()
        if self._clock() >= self._deadline_at:
            self._block(
                kind="deadline_expired",
                error=RouterChronosDeadlineExceeded(run_id=str(self._run_id)),
            )

    def begin_graph_cycle(self, *, superstep: int) -> UUID | None:
        """Begin one distinct LangGraph superstep and return its stable cycle id."""
        if isinstance(superstep, bool) or superstep < 0:
            raise ValueError("RouterChronos superstep must be a non-negative integer")
        self._require_before_deadline()
        if superstep in self._seen_supersteps:
            return None
        if self._graph_cycles >= self._max_graph_cycles:
            self._block(
                kind="graph_cycle_budget_exhausted",
                error=RouterChronosCycleBudgetExceeded(run_id=str(self._run_id)),
            )
        self._seen_supersteps.add(superstep)
        self._graph_cycles += 1
        return uuid5(
            NAMESPACE_URL,
            f"contextunity:router-chronos:v1:{self._run_id}:superstep:{superstep}",
        )

    def begin_node_attempt(self) -> None:
        """Begin one secured node attempt before its implementation executes."""
        self._require_before_deadline()
        if self._node_attempts >= self._max_node_attempts:
            self._block(
                kind="node_attempt_budget_exhausted",
                error=RouterChronosAttemptBudgetExceeded(run_id=str(self._run_id)),
            )
        self._node_attempts += 1


__all__ = [
    "RouterChronos",
    "RouterChronosAttemptBudgetExceeded",
    "RouterChronosCycleBudgetExceeded",
    "RouterChronosDeadlineExceeded",
    "RouterChronosError",
]
