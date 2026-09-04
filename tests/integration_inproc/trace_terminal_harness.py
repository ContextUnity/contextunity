"""Canonical terminal trace wires shared by in-process Brain tests."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from contextunity.core.sdk.agentic_guidance import AGENTIC_GUIDANCE_POLICY_V1_DIGEST
from contextunity.core.sdk.execution_trace import terminal_trace_with_digest
from contextunity.core.sdk.types import TerminalTraceContentWire, TerminalTraceWire, TraceStepWire


def terminal_trace(
    *,
    tenant_id: str,
    user_id: str,
    status: Literal["succeeded", "failed", "cancelled"],
) -> TerminalTraceWire:
    """Build one minimal valid v3 terminal trace for public Brain RPC tests."""
    terminal_reason: Literal[
        "verified_success",
        "failed",
        "cancelled",
    ]
    if status == "succeeded":
        terminal_reason = "verified_success"
    elif status == "failed":
        terminal_reason = "failed"
    else:
        terminal_reason = "cancelled"
    content: TerminalTraceContentWire = {
        "schema_version": "contextunity.execution-trace/v3",
        "trace_id": str(uuid4()),
        "graph_run_id": str(uuid4()),
        "tenant_id": tenant_id,
        "agent_id": "inproc-trace-agent",
        "session_id": "inproc-trace-session",
        "user_id": user_id,
        "project_id": "test-project",
        "graph_name": "inproc-trace",
        "terminal_status": status,
        "terminal_reason": terminal_reason,
        "duration_ms": 1,
        "steps": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["test:inproc-terminal-trace"],
        "security_flags": [],
    }
    return terminal_trace_with_digest(content)


def terminal_trace_with_artifact_user(
    *,
    tenant_id: str,
    trace_user_id: str,
    artifact_user_id: str,
) -> TerminalTraceWire:
    """Build one v4 terminal trace whose model artifact has the requested user."""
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
    content: TerminalTraceContentWire = {
        "schema_version": "contextunity.execution-trace/v4",
        "trace_id": trace_id,
        "graph_run_id": graph_run_id,
        "tenant_id": tenant_id,
        "agent_id": "inproc-trace-agent",
        "session_id": "inproc-trace-session",
        "user_id": trace_user_id,
        "project_id": "test-project",
        "graph_name": "inproc-trace",
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 1,
        "steps": [model_step],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "prompt_evidence": [],
        "provenance": ["test:inproc-terminal-trace"],
        "security_flags": [],
    }
    return terminal_trace_with_digest(content)
