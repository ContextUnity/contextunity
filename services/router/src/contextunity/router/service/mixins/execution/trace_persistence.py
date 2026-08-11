"""Typed Brain terminal-trace persistence owner."""

from __future__ import annotations

from contextunity.core.sdk.responses import TraceFinalizationReceipt

from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    BrainExecutionTraceFinalizer,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload


async def finalize_terminal_trace(
    *,
    tenant_id: str,
    params: ExecuteAgentPayload,
    metadata: ExecutionMetadata,
    effective_user_id: str | None,
    graph_name: str,
    terminal_snapshot: TerminalTraceSnapshot,
) -> TraceFinalizationReceipt:
    """Persist one normalized terminal snapshot through the typed Brain port."""
    identity = terminal_snapshot.identity
    if identity.tenant_id != tenant_id or identity.graph_id != graph_name:
        raise ValueError("terminal trace identity does not match persistence input")
    session_raw = metadata.get("session_id")
    session_id = session_raw if isinstance(session_raw, str) and session_raw else None
    return await BrainExecutionTraceFinalizer().finalize(
        terminal_snapshot,
        agent_id=params.agent_id or graph_name,
        session_id=session_id,
        user_id=effective_user_id,
    )


__all__ = ["finalize_terminal_trace"]
