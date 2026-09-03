"""Graph fixtures for RouterCensor and RouterChronos terminal evidence cases."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from contextunity.core.faults import FaultClass
from contextunity.core.udb import DebugCase, UdbComparisonKey
from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state
from contextunity.router.modules.observability.run_evidence import FaultRef

from .runtime_evidence_production_support import (
    GRAPH_ID,
    GRAPH_KEY,
    NODE_NAME,
    PROJECT_ID,
    Graph,
)


def make_censor_debug_case(
    case_id: UUID,
    *,
    fault_class: FaultClass,
    fault_count: int,
) -> DebugCase:
    now = datetime.now(UTC)
    return DebugCase(
        case_id=case_id,
        tenant_id="tenant-1",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="d" * 64,
        fault_class=fault_class,
        operation_kind="secure_node",
        policy_version="contextunity.error-evidence/v1",
        comparison_key=UdbComparisonKey(
            tenant_id="tenant-1",
            operation_kind="secure_node",
            subject_ref="node:worker",
            capability_class="router:node-execution",
        ),
        state="open",
        fault_count=fault_count,
        success_count=0,
        q_error=(fault_count + 1) / (fault_count + 2),
        case_revision=1,
        first_occurred_at=now,
        last_occurred_at=now,
    )


def _record_external_fault(case_id: UUID, occurrence_id: UUID) -> None:
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_run_recorder,
        get_active_secured_node_attempt,
    )

    recorder = get_active_run_recorder()
    if recorder is not None:
        recorder.record_fault(
            fault_ref=FaultRef(
                occurrence_id,
                case_ref_id=case_id,
                attempt_id=get_active_secured_node_attempt(),
            )
        )


class CyclicBudgetGraph(Graph):
    """Exercise the in-run C0 superstep bound through a secured node."""

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = input, config, kwargs

        async def cycle_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
            _ = state, config
            return {"answer": "cycle-step"}

        secure = make_secure_node(
            "cycle-node", cycle_node, {"pii_masking": False}, requires_llm=False
        )
        state: dict[str, object] = {
            "tenant_id": "tenant-1",
            "metadata": {
                "graph_name": GRAPH_ID,
                "project_config": {
                    "project_id": PROJECT_ID,
                    "registration_hash": "a" * 64,
                    "allowed_tenants": ["tenant-1"],
                    "graph": {
                        GRAPH_KEY: {
                            "config": {},
                            "nodes": [
                                {"name": "verifier", "type": "agent"},
                                {"name": "worker", "type": "agent"},
                                {"name": NODE_NAME, "type": "agent"},
                            ],
                        }
                    },
                },
            },
        }
        graph_state = require_graph_state(state)
        await secure(graph_state, {"metadata": {"langgraph_step": 0}})
        await secure(graph_state, {"metadata": {"langgraph_step": 1}})
        raise AssertionError("unreachable after closed RouterChronos scheduling decision")


class CensorGraph(Graph):
    """One real secured node evaluated by the request-scoped RouterCensor."""

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = kwargs

        async def node(state: GraphState, config: RunnableConfig) -> StateUpdate:
            _ = state, config
            return {"answer": "agent-ok"}

        secure = make_secure_node("worker", node, {"pii_masking": False}, requires_llm=False)
        return await secure(require_graph_state(input), config or {})


class CensorRetryGraph(CensorGraph):
    """One retryable secured-node failure followed by success."""

    def __init__(self, *, case_id: UUID, occurrence_id: UUID) -> None:
        self._case_id = case_id
        self._occurrence_id = occurrence_id
        super().__init__(failure=None)

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = kwargs
        attempts = 0

        async def node(state: GraphState, config: RunnableConfig) -> StateUpdate:
            nonlocal attempts
            _ = state, config
            attempts += 1
            if attempts == 1:
                _record_external_fault(self._case_id, self._occurrence_id)
                raise RuntimeError("retryable test failure")
            return {"answer": "agent-ok"}

        secure = make_secure_node("worker", node, {"pii_masking": False}, requires_llm=False)
        return await secure(require_graph_state(input), config or {})


class CensorReplanGraph(CensorGraph):
    """Repeated secured work that terminates through a typed replan request."""

    def __init__(self, *, case_id: UUID, occurrence_id: UUID) -> None:
        self._case_id = case_id
        self._occurrence_id = occurrence_id
        super().__init__(failure=None)

    async def ainvoke(
        self, input: object, *, config: RunnableConfig | None = None, **kwargs: object
    ) -> object:
        _ = kwargs
        seeded = False

        async def node(state: GraphState, config: RunnableConfig) -> StateUpdate:
            nonlocal seeded
            _ = state, config
            if not seeded:
                _record_external_fault(self._case_id, self._occurrence_id)
                seeded = True
            return {"answer": "still-stalled"}

        secure = make_secure_node("worker", node, {"pii_masking": False}, requires_llm=False)
        graph_state = require_graph_state(input)
        run_config: RunnableConfig = config or {}
        await secure(graph_state, run_config)
        await secure(graph_state, run_config)
        return await secure(graph_state, run_config)
