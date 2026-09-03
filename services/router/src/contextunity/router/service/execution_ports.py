"""Public execution collaborators owned by the Router service composition root."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from contextunity.core import ContextToken
from contextunity.core import ContextUnit as ContextUnitModel
from contextunity.core.sdk.responses import TraceFinalizationReceipt

from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    ProjectGraphMap,
    ResolvedGraph,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.security import validate_dispatcher_access


class DispatcherAccessPort(Protocol):
    """Validate a Router execution request under its declared permission."""

    def __call__(
        self,
        unit: ContextUnitModel,
        context: object,
        *,
        permission: str = ...,
        rpc_name: str = ...,
    ) -> ContextToken: ...


class GraphResolutionPort(Protocol):
    """Resolve a registered graph for a verified tenant."""

    def __call__(
        self,
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph: ...


class TerminalTraceWriter(Protocol):
    """Submit one normalized terminal trace to the Router's typed Brain boundary."""

    async def __call__(
        self,
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt: ...


@dataclass(frozen=True, slots=True)
class DispatcherExecutionPorts:
    """Explicit Router execution dependencies for the public service constructor."""

    access: DispatcherAccessPort
    resolve_graph: GraphResolutionPort
    terminal_writer: TerminalTraceWriter | None


def default_dispatcher_execution_ports() -> DispatcherExecutionPorts:
    """Build the production execution ports without changing runtime defaults."""
    from contextunity.router.service.mixins.execution.node import resolve_graph_for_dispatcher

    return DispatcherExecutionPorts(
        access=validate_dispatcher_access,
        resolve_graph=resolve_graph_for_dispatcher,
        terminal_writer=None,
    )


__all__ = [
    "DispatcherAccessPort",
    "DispatcherExecutionPorts",
    "GraphResolutionPort",
    "TerminalTraceWriter",
    "default_dispatcher_execution_ports",
]
