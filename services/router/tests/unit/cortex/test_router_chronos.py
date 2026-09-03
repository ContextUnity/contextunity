"""RouterChronos bounded in-GraphRun control tests."""

from __future__ import annotations

from uuid import UUID

import pytest

from contextunity.router.cortex.router_chronos import (
    RouterChronos,
    RouterChronosAttemptBudgetExceeded,
    RouterChronosCycleBudgetExceeded,
    RouterChronosDeadlineExceeded,
)
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder

RUN_ID = UUID("40000000-0000-4000-8000-000000000001")
TRACE_ID = UUID("40000000-0000-4000-8000-000000000002")


class _Clock:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value


def _recorder() -> InMemoryRunRecorder:
    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user-1",
        project_id="project-1",
        graph_id="project:project-1:graph-1",
        run_id=RUN_ID,
        trace_id=TRACE_ID,
    )
    return InMemoryRunRecorder(identity, CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID))


def test_chronos_records_resolved_start_and_schedule_eligibility() -> None:
    recorder = _recorder()
    chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=10,
        max_node_attempts=2,
        max_graph_cycles=2,
        recorder=recorder,
        clock=_Clock(),
    )

    cycle_id = chronos.begin_graph_cycle(superstep=0)
    assert cycle_id is not None
    assert chronos.begin_graph_cycle(superstep=0) is None
    same_run_chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=10,
        max_node_attempts=2,
        max_graph_cycles=2,
        recorder=_recorder(),
        clock=_Clock(),
    )
    assert same_run_chronos.begin_graph_cycle(superstep=0) == cycle_id
    assert chronos.begin_graph_cycle(superstep=1) != cycle_id
    chronos.begin_node_attempt()

    snapshot = recorder.control_snapshot()
    assert tuple(decision.kind for decision in snapshot.chronos_decisions) == (
        "run_started",
        "schedule_eligible",
    )
    assert tuple(decision.sequence for decision in snapshot.chronos_decisions) == (0, 1)
    assert snapshot.chronos_decisions[0].run_id == RUN_ID
    assert snapshot.chronos_decisions[0].deadline_ms == 10_000


@pytest.mark.parametrize(
    ("max_wall_time_seconds", "max_node_attempts", "max_graph_cycles"),
    ((0.0, 1, 1), (1.0, 0, 1), (1.0, 1, 0)),
)
def test_chronos_rejects_non_positive_constructor_ceilings(
    max_wall_time_seconds: float,
    max_node_attempts: int,
    max_graph_cycles: int,
) -> None:
    with pytest.raises(ValueError):
        RouterChronos(
            run_id=RUN_ID,
            max_wall_time_seconds=max_wall_time_seconds,
            max_node_attempts=max_node_attempts,
            max_graph_cycles=max_graph_cycles,
            recorder=_recorder(),
            clock=_Clock(),
        )


@pytest.mark.parametrize("superstep", (-1, True))
def test_chronos_rejects_negative_and_boolean_supersteps(superstep: int | bool) -> None:
    chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=10,
        max_node_attempts=2,
        max_graph_cycles=2,
        recorder=_recorder(),
        clock=_Clock(),
    )

    with pytest.raises(ValueError):
        chronos.begin_graph_cycle(superstep=superstep)


def test_chronos_blocks_new_work_after_deadline_with_closed_evidence() -> None:
    recorder = _recorder()
    clock = _Clock()
    chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=1,
        max_node_attempts=2,
        max_graph_cycles=2,
        recorder=recorder,
        clock=clock,
    )
    clock.value += 1

    with pytest.raises(RouterChronosDeadlineExceeded):
        chronos.begin_node_attempt()
    with pytest.raises(RouterChronosDeadlineExceeded):
        chronos.begin_graph_cycle(superstep=0)

    decisions = recorder.control_snapshot().chronos_decisions
    assert tuple(decision.kind for decision in decisions) == (
        "run_started",
        "schedule_eligible",
        "deadline_expired",
    )
    assert decisions[-1].elapsed_ms == decisions[-1].deadline_ms


def test_chronos_keeps_attempt_and_graph_cycle_budgets_distinct() -> None:
    recorder = _recorder()
    chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=10,
        max_node_attempts=1,
        max_graph_cycles=1,
        recorder=recorder,
        clock=_Clock(),
    )

    chronos.begin_graph_cycle(superstep=0)
    chronos.begin_node_attempt()
    with pytest.raises(RouterChronosAttemptBudgetExceeded):
        chronos.begin_node_attempt()

    decisions = recorder.control_snapshot().chronos_decisions
    assert decisions[-1].kind == "node_attempt_budget_exhausted"

    cycle_recorder = _recorder()
    cycle_chronos = RouterChronos(
        run_id=RUN_ID,
        max_wall_time_seconds=10,
        max_node_attempts=2,
        max_graph_cycles=1,
        recorder=cycle_recorder,
        clock=_Clock(),
    )
    cycle_chronos.begin_graph_cycle(superstep=0)
    with pytest.raises(RouterChronosCycleBudgetExceeded):
        cycle_chronos.begin_graph_cycle(superstep=1)

    assert cycle_recorder.control_snapshot().chronos_decisions[-1].kind == (
        "graph_cycle_budget_exhausted"
    )


pytestmark = pytest.mark.ordinary
