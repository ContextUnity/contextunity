"""Execution mixin package -- agent, node, and dispatcher execution RPC handlers."""

from .agent import AgentExecutionMixin
from .dispatcher import DispatcherExecutionMixin
from .helpers import _resolve_tenant_id
from .node import NodeExecutionMixin


class ExecutionMixin(AgentExecutionMixin, DispatcherExecutionMixin, NodeExecutionMixin):
    """Mixin providing ExecuteAgent, ExecuteDispatcher, StreamDispatcher, ExecuteNode handlers."""


__all__ = ["ExecutionMixin", "_resolve_tenant_id"]
