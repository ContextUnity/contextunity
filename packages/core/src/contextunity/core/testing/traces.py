"""Canonical v1 terminal execution-trace factories for public Brain RPC tests."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from contextunity.core.sdk.agentic_guidance import AGENTIC_GUIDANCE_POLICY_V1_DIGEST
from contextunity.core.sdk.execution_trace import TERMINAL_TRACE_SCHEMA_V1, terminal_trace_with_digest
from contextunity.core.sdk.types import TerminalTraceContentWire, TerminalTraceWire, TraceStepWire
from contextunity.core.search_cells import terminal_project_scope_path


def _content(
    *,
    tenant_id: str,
    user_id: str,
    status: Literal["succeeded", "failed", "cancelled"],
    agent_id: str,
    session_id: str,
    graph_name: str,
    project_id: str,
    trace_id: str,
    graph_run_id: str,
    steps: list[TraceStepWire],
    model_attempts: int,
) -> TerminalTraceContentWire:
    terminal_reason: Literal["verified_success", "failed", "cancelled"]
    if status == "succeeded":
        terminal_reason = "verified_success"
    elif status == "failed":
        terminal_reason = "failed"
    else:
        terminal_reason = "cancelled"
    return {
        "schema_version": TERMINAL_TRACE_SCHEMA_V1,
        "trace_id": trace_id,
        "graph_run_id": graph_run_id,
        "tenant_id": tenant_id,
        "agent_id": agent_id,
        "session_id": session_id,
        "user_id": user_id,
        "project_id": project_id,
        "graph_name": graph_name,
        "source_scope_path": terminal_project_scope_path(tenant_id=tenant_id, project_id=project_id),
        "terminal_status": status,
        "terminal_reason": terminal_reason,
        "duration_ms": 1,
        "steps": steps,
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["test:inproc-terminal-trace"],
        "security_flags": [],
        "control_evidence": {
            "node_attempts": 0,
            "failed_node_attempts": 0,
            "model_attempts": model_attempts,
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


def terminal_trace(
    *,
    tenant_id: str,
    user_id: str,
    status: Literal["succeeded", "failed", "cancelled"],
    agent_id: str = "inproc-trace-agent",
    session_id: str = "inproc-trace-session",
    graph_name: str = "inproc-trace",
    project_id: str = "test-project",
) -> TerminalTraceWire:
    """Build one minimal valid v1 terminal trace for public Brain RPC tests."""
    content = _content(
        tenant_id=tenant_id,
        user_id=user_id,
        status=status,
        agent_id=agent_id,
        session_id=session_id,
        graph_name=graph_name,
        project_id=project_id,
        trace_id=str(uuid4()),
        graph_run_id=str(uuid4()),
        steps=[],
        model_attempts=0,
    )
    return terminal_trace_with_digest(content)


def terminal_trace_with_artifact_user(
    *,
    tenant_id: str,
    trace_user_id: str,
    artifact_user_id: str,
) -> TerminalTraceWire:
    """Build one v1 terminal trace whose model artifact has the requested user."""
    trace_id = str(uuid4())
    graph_run_id = str(uuid4())
    invocation_id = str(uuid4())
    attempt_id = str(uuid4())
    model_step: TraceStepWire = {
        "sequence": 0,
        "attempt_id": attempt_id,
        "invocation_id": invocation_id,
        "kind": "model",
        "name": "inproc-model",
        "status": "succeeded",
        "duration_ms": 1,
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "guidance_evidence": {
            "origin": "platform_classify",
            "purpose": "classification",
            "mode": "forbidden",
            "outcome": "not_applicable",
            "policy_version": "v1",
            "policy_digest": AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
            "descriptor": None,
        },
        "artifact_ref": {
            "artifact_id": str(uuid4()),
            "identity": {
                "tenant_id": tenant_id,
                "project_id": "test-project",
                "user_id": artifact_user_id,
                "trace_id": trace_id,
                "graph_run_id": graph_run_id,
                "invocation_id": invocation_id,
                "provider_attempt_id": attempt_id,
                "artifact_kind": "model_io",
            },
            "capture_state": "disabled",
            "storage_state": "purged",
            "request_bytes": 0,
            "response_bytes": 0,
        },
    }
    content = _content(
        tenant_id=tenant_id,
        user_id=trace_user_id,
        status="succeeded",
        agent_id="inproc-trace-agent",
        session_id="inproc-trace-session",
        graph_name="inproc-trace",
        project_id="test-project",
        trace_id=trace_id,
        graph_run_id=graph_run_id,
        steps=[model_step],
        model_attempts=1,
    )
    return terminal_trace_with_digest(content)
