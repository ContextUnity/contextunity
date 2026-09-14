"""Identity-bound invariants for terminal execution trace payloads."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from contextunity.core.search_cells import ScopePath, terminal_project_scope_path

from .terminal_trace_steps import TraceStepPayload

TERMINAL_TRACE_V8 = "contextunity.execution-trace/v8"


def validate_terminal_source_scope(
    *,
    schema_version: object,
    tenant_id: object,
    project_id: object,
    source_scope_path: object,
) -> ScopePath | None:
    """Accept only the v8 project root recomputed from terminal identity."""
    if schema_version != TERMINAL_TRACE_V8:
        if source_scope_path is not None:
            raise ValueError("terminal source scope requires execution trace v8")
        return None
    if not isinstance(tenant_id, str) or not isinstance(project_id, str):
        raise ValueError("terminal source scope requires string tenant and project identities")
    expected = terminal_project_scope_path(tenant_id=tenant_id, project_id=project_id)
    if source_scope_path != expected:
        raise ValueError("terminal source scope does not match terminal tenant/project")
    return expected


def validate_terminal_artifact_binding(
    steps: Sequence[TraceStepPayload],
    *,
    tenant_id: str,
    project_id: str,
    user_id: str | None,
    trace_id: UUID,
    graph_run_id: UUID,
) -> None:
    """Fail closed when a protected model artifact is not bound to this trace."""
    for step in steps:
        ref = step.artifact_ref
        if ref is None:
            continue
        identity = ref.identity
        if (
            identity.tenant_id != tenant_id
            or identity.project_id != project_id
            or identity.user_id != user_id
            or identity.trace_id != trace_id
            or identity.graph_run_id != graph_run_id
        ):
            raise ValueError("protected artifact ref does not match terminal trace identity")


__all__ = [
    "TERMINAL_TRACE_V8",
    "validate_terminal_artifact_binding",
    "validate_terminal_source_scope",
]
