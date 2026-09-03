"""Tests for fan-out compiler (Phase 6.3)."""

from uuid import UUID

import pytest

from contextunity.router.cortex.compiler.state import (
    compile_fanout_topology,
    create_condition,
)
from contextunity.router.cortex.task_dag import (
    FanoutSlot,
    FanoutTopology,
    TaskDagLifecycleError,
)
from contextunity.router.cortex.types import require_graph_state
from contextunity.router.modules.observability.run_evidence import EvidenceHash, ExecutionIdentity


def _topology(*slots: tuple[str, str]) -> FanoutTopology:
    return FanoutTopology(
        group_id="fanout:intent_route",
        slots=tuple(FanoutSlot(slot_id=slot_id, target_node=target) for slot_id, target in slots),
    )


def test_regular_condition_route():
    """If condition returns a normal string, route as normal."""
    cond_map = {"skip_retrieve": "generate"}
    condition_fn = create_condition("intent_route", cond_map)

    state = require_graph_state({"final_output": {"intent_route": "skip_retrieve"}})
    result = condition_fn(state)
    assert result == "skip_retrieve"


def test_fan_out_condition():
    """Generates Send() objects for each selected source when intent_route='selected_sources_fanout'."""
    cond_map = {"vector": "retrieve", "sql": "plan"}
    condition_fn = create_condition("intent_route", cond_map)

    state = require_graph_state(
        {
            "final_output": {"intent_route": "selected_sources_fanout"},
            "selected_sources": ["wiki_vector", "sales_sql"],
            "config": {
                "data_sources": [
                    {"binding": "wiki_vector", "type": "vector"},
                    {"binding": "sales_sql", "type": "sql"},
                ]
            },
        }
    )

    result = condition_fn(state)
    assert isinstance(result, list)
    assert len(result) == 2
    assert result[0].node == "retrieve"
    assert result[0].arg == {"__source_binding__": "wiki_vector"}
    assert result[1].node == "plan"
    assert result[1].arg == {"__source_binding__": "sales_sql"}


def test_fanout_emits_closed_contribution_request_when_runtime_gate_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(
        runtime_evidence_setup,
        "get_active_runtime_evidence_identity",
        lambda: identity,
    )

    condition_fn = create_condition(
        "intent_route",
        {"vector": "retrieve", "sql": "plan"},
        fanout_topology=_topology(("wiki_vector", "retrieve"), ("sales_sql", "plan")),
    )
    sends = condition_fn(
        require_graph_state(
            {
                "final_output": {"intent_route": "selected_sources_fanout"},
                "selected_sources": ["wiki_vector", "sales_sql"],
                "config": {
                    "data_sources": [
                        {"binding": "wiki_vector", "type": "vector"},
                        {"binding": "sales_sql", "type": "sql"},
                    ]
                },
            }
        )
    )

    assert isinstance(sends, list)
    request = sends[0].arg["__dag_contribution"]
    assert request == {
        "schema_version": "contextunity.fanout-contribution-request/v1",
        "dag_id": "graph-1",
        "group_id": "fanout:intent_route",
        "slot_id": "wiki_vector",
        "expected_slots": ["wiki_vector", "sales_sql"],
        "run_id": str(identity.run_id),
        "tenant_id": "tenant-1",
    }


def test_task_dag_fanout_rejects_duplicate_or_undeclared_slots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(
        runtime_evidence_setup,
        "get_active_runtime_evidence_identity",
        lambda: identity,
    )
    condition_fn = create_condition(
        "intent_route",
        {"vector": "retrieve"},
        fanout_topology=_topology(("wiki_vector", "retrieve")),
    )

    with pytest.raises(TaskDagLifecycleError, match="duplicate"):
        condition_fn(
            require_graph_state(
                {
                    "final_output": {"intent_route": "selected_sources_fanout"},
                    "selected_sources": ["wiki_vector", "wiki_vector"],
                    "config": {"data_sources": [{"binding": "wiki_vector", "type": "vector"}]},
                }
            )
        )
    with pytest.raises(TaskDagLifecycleError, match="declared topology"):
        condition_fn(
            require_graph_state(
                {
                    "final_output": {"intent_route": "selected_sources_fanout"},
                    "selected_sources": ["unknown_source"],
                    "config": {"data_sources": []},
                }
            )
        )


def test_task_dag_fanout_uses_compiled_declared_slot_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    identity = ExecutionIdentity(
        tenant_id="tenant-1",
        principal_id="user:1",
        project_id="project-1",
        graph_id="graph-1",
        run_id=UUID("00000000-0000-4000-8000-000000000001"),
        trace_id=UUID("00000000-0000-4000-8000-000000000002"),
        registration_hash=EvidenceHash("a" * 64),
    )
    monkeypatch.setattr(runtime_evidence_setup, "task_dag_lifecycle_enabled", lambda: True)
    monkeypatch.setattr(
        runtime_evidence_setup, "get_active_runtime_evidence_identity", lambda: identity
    )
    topology = compile_fanout_topology(
        condition_key="intent_route",
        cond_map={"vector": "retrieve", "sql": "plan"},
        manifest={
            # build_from_template creates this unrelated runtime bag while
            # retaining compiled sources at the manifest root.
            "config": {"memory": {"inject": True}},
            "data_sources": [
                {"binding": "wiki_vector", "type": "vector"},
                {"binding": "sales_sql", "type": "sql"},
            ],
        },
    )
    assert topology is not None
    condition_fn = create_condition(
        "intent_route",
        {"vector": "retrieve", "sql": "plan"},
        fanout_topology=topology,
    )

    sends = condition_fn(
        require_graph_state(
            {
                "final_output": {"intent_route": "selected_sources_fanout"},
                "selected_sources": ["sales_sql", "wiki_vector"],
                # A hostile runtime config cannot redefine the compiler-owned route.
                "config": {"data_sources": [{"binding": "sales_sql", "type": "vector"}]},
            }
        )
    )

    assert isinstance(sends, list)
    assert [send.node for send in sends] == ["retrieve", "plan"]
    assert sends[0].arg["__dag_contribution"]["expected_slots"] == [
        "wiki_vector",
        "sales_sql",
    ]


@pytest.mark.parametrize(
    "sources",
    (
        [
            {"binding": "source-a", "type": "vector"},
            {"binding": "source-b", "type": "missing-route"},
        ],
        [{"binding": "source-a"}],
        ["not-an-object"],
    ),
)
def test_compiler_rejects_nonempty_malformed_or_unroutable_topology(sources: object) -> None:
    from contextunity.router.core.exceptions import RouterGraphBuilderError

    with pytest.raises(RouterGraphBuilderError):
        compile_fanout_topology(
            condition_key="intent_route",
            cond_map={"vector": "retrieve"},
            manifest={"data_sources": sources},
        )


def test_compiler_ignores_empty_declared_fanout_topology() -> None:
    assert (
        compile_fanout_topology(
            condition_key="intent_route",
            cond_map={"vector": "retrieve"},
            manifest={
                "config": {"memory": {"inject": True}},
                "data_sources": [],
            },
        )
        is None
    )


def test_fan_out_empty_sources_fallback():
    """If 'selected_sources_fanout' is requested but no sources selected, fallback to no_results."""
    cond_map = {"vector": "retrieve", "sql": "plan"}
    condition_fn = create_condition("intent_route", cond_map)

    state = require_graph_state(
        {
            "final_output": {"intent_route": "selected_sources_fanout"},
            "selected_sources": [],
            "config": {"data_sources": []},
        }
    )

    result = condition_fn(state)
    assert result == "no_results"


pytestmark = pytest.mark.ordinary
