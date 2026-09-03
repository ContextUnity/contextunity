"""Production-owned sanitization for dispatcher tool selection."""

from __future__ import annotations

from contextunity.router.cortex.config_resolution import metadata_project_id
from contextunity.router.cortex.dispatcher_agent.runtime_ports import DispatcherToolRequest
from contextunity.router.cortex.types import GraphState


def make_dispatcher_tool_request(
    state: GraphState, *, tenant_id: str | None
) -> DispatcherToolRequest:
    """Copy only tool-selection metadata from graph state into a frozen request."""
    return DispatcherToolRequest(
        project_id=metadata_project_id(state),
        allowed_tools=tuple(state["allowed_tools"]),
        denied_tools=tuple(state["denied_tools"]),
        hitl_approved=state.get("hitl_approved") is True,
        tenant_id=tenant_id,
        iteration=state.get("iteration", 0),
    )


__all__ = ["make_dispatcher_tool_request"]
