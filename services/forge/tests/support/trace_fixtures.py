"""Canonical terminal-trace fixtures owned by Forge dashboard tests."""

from __future__ import annotations

from uuid import uuid4

from contextunity.core.sdk.execution_trace import terminal_trace_digest
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.types import JsonDict


def canonical_terminal_trace(
    *,
    tenant_id: str,
    agent_id: str,
    graph_name: str,
    user_id: str | None = "user-a",
    session_id: str | None = "session-a",
) -> JsonDict:
    """Build the smallest valid, closed execution-trace/v1 dashboard fixture."""
    trace: JsonDict = {
        "schema_version": "contextunity.execution-trace/v1",
        "trace_id": str(uuid4()),
        "graph_run_id": str(uuid4()),
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "session_id": session_id,
        "user_id": user_id,
        "project_id": "project-a",
        "graph_name": graph_name,
        "source_scope_path": terminal_project_scope_path(
            tenant_id=tenant_id, project_id="project-a"
        ),
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 25,
        "steps": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["router:terminal"],
        "security_flags": [],
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": 0,
            "failed_model_attempts": 0,
            "tool_attempts": 1,
            "failed_tool_attempts": 0,
            "graph_cycles": 0,
            "contribution_refs": [],
            "invalid_contribution_refs": [],
            "fault_refs": [],
            "effect_receipt_refs": ["44444444-4444-4444-8444-444444444444"],
            "effect_receipts": [
                {
                    "receipt_id": "44444444-4444-4444-8444-444444444444",
                    "operation_id": "55555555-5555-4555-8555-555555555555",
                    "idempotency_key": "66666666-6666-4666-8666-666666666666",
                    "effect_state": "committed",
                    "replay_safe": False,
                    "adapter_id": "federated:write",
                    "capability_id": "federated:write",
                    "effect_or_result_hash": "b" * 64,
                }
            ],
            "fan_in_refs": [],
            "graph_cycle_refs": [],
            "chronos_decisions": [],
            "brain_reads": [],
        },
    }
    redigest_terminal_trace(trace)
    return trace


def redigest_terminal_trace(trace: JsonDict) -> None:
    """Refresh a fixture after a canonical v1 mutation."""
    trace["digest"] = terminal_trace_digest(trace)
