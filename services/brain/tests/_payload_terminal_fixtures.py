"""Typed fixtures shared by terminal payload contract cases."""

from __future__ import annotations

from contextunity.core.narrowing import str_list_as_json
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.types import JsonDict


def terminal_trace_wire() -> JsonDict:
    """Build the minimal valid terminal trace wire payload."""
    return {
        "schema_version": "contextunity.execution-trace/v1",
        "trace_id": "11111111-1111-4111-8111-111111111111",
        "graph_run_id": "22222222-2222-4222-8222-222222222222",
        "tenant_id": "tenant-a",
        "agent_id": "router-agent",
        "user_id": "user-a",
        "project_id": "project-a",
        "graph_name": "graph-a",
        "source_scope_path": terminal_project_scope_path(
            tenant_id="tenant-a", project_id="project-a"
        ),
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 1,
        "steps": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "control_evidence": empty_control_evidence(),
        "digest": "a" * 64,
    }


def empty_control_evidence(
    *,
    fault_refs: list[str] | None = None,
    effect_receipt_refs: list[str] | None = None,
) -> JsonDict:
    """Build valid empty control evidence with optional canonical references."""
    return {
        "node_attempts": 0,
        "failed_node_attempts": 0,
        "model_attempts": 0,
        "failed_model_attempts": 0,
        "tool_attempts": 0,
        "failed_tool_attempts": 0,
        "graph_cycles": 0,
        "fault_refs": str_list_as_json(fault_refs or []),
        "effect_receipt_refs": str_list_as_json(effect_receipt_refs or []),
    }
