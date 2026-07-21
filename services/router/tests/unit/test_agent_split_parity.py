"""Regression guards for the behavior-preserving agent service split."""

from __future__ import annotations

from types import FunctionType

import pytest

from contextunity.router.service.mixins.execution import agent
from contextunity.router.service.mixins.execution import agent_facade_dependencies as facade
from contextunity.router.service.mixins.execution.agent_unary import UnaryAgentExecutionMixin
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    finalize_runtime_evidence,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata


def test_agent_execution_mixin_owns_both_rpc_handlers() -> None:
    """Generated gRPC registration and reflection keep the original class surface."""
    assert (
        agent.AgentExecutionMixin.__dict__["ExecuteAgent"] is UnaryAgentExecutionMixin.ExecuteAgent
    )
    assert (
        agent.AgentExecutionMixin.__dict__["StreamAgent"] is agent.AgentExecutionMixin.StreamAgent
    )


def test_unary_handler_uses_late_bound_agent_facade_dependencies() -> None:
    """The moved body must call proxies rather than frozen implementation imports."""
    handler = agent.AgentExecutionMixin.ExecuteAgent
    while hasattr(handler, "__wrapped__"):
        handler = handler.__wrapped__
    assert isinstance(handler, FunctionType)
    assert handler.__globals__["prepare_execution"] is facade.prepare_execution
    assert handler.__globals__["check_user_input"] is facade.check_user_input
    assert handler.__globals__["finalize_runtime_evidence"] is finalize_runtime_evidence
    assert "log_execution_trace" not in handler.__globals__
    assert handler.__globals__["_destroy_pii_session"] is facade._destroy_pii_session


def test_old_agent_facade_patch_is_observed_by_unary_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Patching the historical qualified path changes the unary runtime lookup."""
    marker = object()

    def replacement(value: object) -> object:
        assert value is marker
        return marker

    monkeypatch.setattr(agent, "sanitize_for_struct", replacement)

    assert facade.sanitize_for_struct(marker) is marker


@pytest.mark.asyncio
async def test_old_private_cleanup_patch_is_observed_by_unary_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Private cleanup kept its historical facade monkeypatch seam too."""
    metadata: ExecutionMetadata = {}
    observed: list[ExecutionMetadata] = []

    async def replacement(value: ExecutionMetadata) -> None:
        observed.append(value)

    monkeypatch.setattr(agent, "_destroy_pii_session", replacement)

    await facade._destroy_pii_session(metadata)
    assert observed == [metadata]


def test_stream_handler_keeps_agent_module_globals() -> None:
    """The unchanged stream body continues to resolve facade dependencies directly."""
    handler = agent.AgentExecutionMixin.StreamAgent
    while hasattr(handler, "__wrapped__"):
        handler = handler.__wrapped__
    assert isinstance(handler, FunctionType)
    assert handler.__globals__ is agent.__dict__
