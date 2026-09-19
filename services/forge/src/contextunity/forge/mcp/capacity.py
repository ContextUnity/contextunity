"""Crash-safe cross-process admission for Forge MCP tool calls."""

from __future__ import annotations

import asyncio
import fcntl
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

import mcp_types as mt
from contextunity.core.exceptions import ContextUnityError, register_error
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

from contextunity.forge.mcp.admission_queue import (
    acquire_slot as _queue_acquire_slot,
)
from contextunity.forge.mcp.admission_queue import (
    assert_capacity_profile as _queue_assert_capacity_profile,
)
from contextunity.forge.mcp.admission_queue import (
    claim_workspace_execution,
    complete_workspace_ticket,
    complete_workspace_ticket_cleanup,
    enqueue_workspace_ticket,
)
from contextunity.forge.mcp.admission_queue import (
    open_admission_directory as _queue_open_admission_directory,
)

if TYPE_CHECKING:
    from fastmcp.resources.base import ResourceResult

    from contextunity.forge.config import ForgeConfig


class ToolResourceClass(StrEnum):
    STANDARD = "standard"
    HEAVY = "heavy"
    LONG_POLL = "long-poll"


TOOL_RESOURCE_CLASSES = MappingProxyType(
    {
        **dict.fromkeys(
            (
                "get_doc_job_status",
                "enqueue_doc_delete",
                "enqueue_doc_refresh",
                "enqueue_doc_rename",
                "search_cells",
                "retrieve_context_explanation",
                "start_consolidation",
                "get_consolidation_run",
                "explain_consolidation_run",
                "traverse_cell_graph",
                "get_engram_view",
                "focus_engram_view",
                "expand_engram_view",
                "search_docs",
                "get_doc",
                "code_map_build",
                "code_map_query",
                "code_map_explain",
                "code_map_inspect",
                "code_map_impact",
                "code_map_overview",
                "code_map_analyze",
                "session_checkpoint",
                "get_workspace_job_status",
                "subscribe_workspace_job",
                "acknowledge_workspace_job_events",
            ),
            ToolResourceClass.STANDARD,
        ),
        **dict.fromkeys(
            ("code_map_prove_removal", "ast_grep_search", "worktree"), ToolResourceClass.HEAVY
        ),
        "read_workspace_job_events": ToolResourceClass.LONG_POLL,
    }
)
RESOURCE_URI_CLASSES = MappingProxyType({"engram://view/": ToolResourceClass.STANDARD})

WORKSPACE_FIFO_TOOLS: Final = frozenset(
    (
        "code_map_query",
        "code_map_explain",
        "code_map_inspect",
        "code_map_impact",
        "code_map_overview",
        "code_map_analyze",
        "code_map_prove_removal",
        "ast_grep_search",
        "session_checkpoint",
        "worktree",
    )
)


@register_error("FORGE_MCP_CAPACITY")
class ForgeMcpCapacityError(ContextUnityError):
    code = "FORGE_MCP_CAPACITY"
    message = "Forge MCP capacity is temporarily exhausted"
    retryable = True
    remedy = "Retry after 100-500 ms with randomized jitter."


@register_error("FORGE_MCP_ADMISSION_STATE")
class ForgeMcpAdmissionStateError(ContextUnityError):
    code = "FORGE_MCP_ADMISSION_STATE"
    message = "Forge MCP admission state is unavailable or invalid"
    retryable = False
    remedy = None


@register_error("FORGE_MCP_CAPACITY_PROFILE")
class ForgeMcpCapacityProfileError(ContextUnityError):
    code = "FORGE_MCP_CAPACITY_PROFILE"
    message = "Forge MCP capacity profile conflicts with the shared slot namespace"
    retryable = False
    remedy = (
        "Use identical Forge MCP capacity settings for every process sharing the runtime directory."
    )


@dataclass(frozen=True, slots=True)
class CapacitySettings:
    runtime_dir: Path
    global_limit: int
    heavy_limit: int
    long_poll_limit: int

    @classmethod
    def from_config(cls, config: ForgeConfig) -> CapacitySettings:
        return cls(
            Path(config.mcp_runtime_dir),
            config.mcp_capacity_global,
            config.mcp_capacity_heavy,
            config.mcp_capacity_long_poll,
        )


def _capacity_profile(settings: CapacitySettings) -> bytes:
    return (
        f"v1:{settings.global_limit}:{settings.heavy_limit}:{settings.long_poll_limit}\n".encode()
    )


def _open_admission_directory(runtime_dir: Path) -> int:
    return _queue_open_admission_directory(runtime_dir, ForgeMcpAdmissionStateError)


def _acquire_slot(directory_fd: int, prefix: str, limit: int) -> int | None:
    return _queue_acquire_slot(directory_fd, prefix, limit, ForgeMcpAdmissionStateError)


def _assert_capacity_profile(directory_fd: int, settings: CapacitySettings) -> None:
    _queue_assert_capacity_profile(
        directory_fd,
        _capacity_profile(settings),
        ForgeMcpAdmissionStateError,
        ForgeMcpCapacityProfileError,
    )


@dataclass(slots=True)
class AdmissionLease:
    descriptors: list[int]

    def release(self) -> None:
        while self.descriptors:
            descriptor = self.descriptors.pop()
            try:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)


class McpCapacityAdmission:
    """Acquire global/class slots fail-fast or workspace FIFO admission."""

    def __init__(self, settings: CapacitySettings) -> None:
        self.settings = settings

    def initialize(self) -> None:
        directory_fd = _open_admission_directory(self.settings.runtime_dir)
        try:
            _assert_capacity_profile(directory_fd, self.settings)
        finally:
            os.close(directory_fd)

    def acquire(self, tool_name: str) -> AdmissionLease:
        resource_class = TOOL_RESOURCE_CLASSES.get(tool_name)
        if resource_class is None:
            raise ForgeMcpAdmissionStateError()
        return self._acquire_resource_class(resource_class)

    def acquire_resource(self, uri: str) -> AdmissionLease:
        """Acquire the declared class for one closed MCP resource URI."""
        resource_class = next(
            (kind for prefix, kind in RESOURCE_URI_CLASSES.items() if uri.startswith(prefix)),
            None,
        )
        if resource_class is None:
            raise ForgeMcpAdmissionStateError()
        return self._acquire_resource_class(resource_class)

    def _acquire_resource_class(self, resource_class: ToolResourceClass) -> AdmissionLease:
        if sys.platform != "linux":
            raise ForgeMcpAdmissionStateError()
        directory_fd = _open_admission_directory(self.settings.runtime_dir)
        descriptors: list[int] = []
        try:
            _assert_capacity_profile(directory_fd, self.settings)
            global_descriptor = _acquire_slot(directory_fd, "global", self.settings.global_limit)
            if global_descriptor is None:
                raise ForgeMcpCapacityError()
            descriptors.append(global_descriptor)
            class_limit = (
                self.settings.heavy_limit
                if resource_class is ToolResourceClass.HEAVY
                else self.settings.long_poll_limit
            )
            if resource_class is not ToolResourceClass.STANDARD:
                class_descriptor = _acquire_slot(directory_fd, resource_class.value, class_limit)
                if class_descriptor is None:
                    raise ForgeMcpCapacityError()
                descriptors.append(class_descriptor)
            return AdmissionLease(descriptors)
        except BaseException:
            AdmissionLease(descriptors).release()
            raise
        finally:
            os.close(directory_fd)

    async def acquire_for_request(
        self, tool_name: str, workspace_id: str | None = None
    ) -> AdmissionLease:
        if tool_name not in WORKSPACE_FIFO_TOOLS or workspace_id is None:
            return self.acquire(tool_name)
        if sys.platform != "linux":
            raise ForgeMcpAdmissionStateError()
        resource_class = TOOL_RESOURCE_CLASSES[tool_name]
        delay, ticket, execution = 0.01, None, None
        try:
            while True:
                directory_fd = _open_admission_directory(self.settings.runtime_dir)
                try:
                    _assert_capacity_profile(directory_fd, self.settings)
                    ticket = ticket or enqueue_workspace_ticket(
                        directory_fd, workspace_id, ForgeMcpAdmissionStateError
                    )
                    if ticket is not None and execution is None:
                        execution = claim_workspace_execution(
                            directory_fd, workspace_id, ticket, ForgeMcpAdmissionStateError
                        )
                    if execution is not None and ticket is not None:
                        lease = self._try_workspace_capacity(
                            directory_fd, resource_class, execution
                        )
                        if lease is not None and self._complete_ticket(
                            directory_fd, workspace_id, ticket
                        ):
                            ticket, execution = None, None
                            return lease
                        if lease is not None:
                            AdmissionLease(lease.descriptors[1:]).release()
                            lease.descriptors = [execution]
                finally:
                    os.close(directory_fd)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 0.1)
        finally:
            if execution is not None:
                AdmissionLease([execution]).release()
            if ticket is not None:
                await complete_workspace_ticket_cleanup(
                    lambda: self._discard_ticket(workspace_id, ticket)
                )

    def _try_workspace_capacity(
        self, directory_fd: int, resource_class: ToolResourceClass, execution: int
    ) -> AdmissionLease | None:
        descriptors = [execution]
        global_descriptor = _acquire_slot(directory_fd, "global", self.settings.global_limit)
        if global_descriptor is None:
            return None
        descriptors.append(global_descriptor)
        if resource_class is ToolResourceClass.STANDARD:
            return AdmissionLease(descriptors)
        try:
            limit = (
                self.settings.heavy_limit
                if resource_class is ToolResourceClass.HEAVY
                else self.settings.long_poll_limit
            )
            class_descriptor = _acquire_slot(directory_fd, resource_class.value, limit)
            if class_descriptor is not None:
                descriptors.append(class_descriptor)
                return AdmissionLease(descriptors)
            return None
        finally:
            if len(descriptors) == 2:
                AdmissionLease([global_descriptor]).release()

    def _complete_ticket(self, directory_fd: int, workspace_id: str, ticket: str) -> bool:
        return complete_workspace_ticket(
            directory_fd, workspace_id, ticket, ForgeMcpAdmissionStateError
        )

    def _discard_ticket(self, workspace_id: str, ticket: str) -> bool:
        directory_fd = _open_admission_directory(self.settings.runtime_dir)
        try:
            _assert_capacity_profile(directory_fd, self.settings)
            return complete_workspace_ticket(
                directory_fd, workspace_id, ticket, ForgeMcpAdmissionStateError
            )
        finally:
            os.close(directory_fd)


class ForgeMcpCapacityMiddleware(Middleware):
    """Hold cross-process admission until a tool or resource read terminates."""

    def __init__(
        self, admission: McpCapacityAdmission, workspace_id: Callable[[], str] | None = None
    ) -> None:
        self.admission = admission
        self._workspace_id = workspace_id
        self._resolved_workspace_id: str | None = None

    def _workspace_for_tool(self, tool_name: str) -> str | None:
        if tool_name not in WORKSPACE_FIFO_TOOLS:
            return None
        if self._resolved_workspace_id is None and self._workspace_id is not None:
            self._resolved_workspace_id = self._workspace_id()
        return self._resolved_workspace_id

    async def on_notification(
        self,
        context: MiddlewareContext[mt.Notification[Any, Any]],
        call_next: CallNext[mt.Notification[Any, Any], Any],
    ) -> object:
        """Relay FastMCP's post-application cancellation notification to owned work."""
        if isinstance(context.message, mt.CancelledNotification):
            request_id = context.message.params.request_id
            if request_id is not None:
                from contextunity.forge.workspace.code_map_request import cancel_workspace_request

                cancel_workspace_request(request_id)
        return await call_next(context)

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        tool_name = getattr(context.message, "name", "") or ""
        workspace_id = self._workspace_for_tool(tool_name)
        lease = (
            await self.admission.acquire_for_request(tool_name, workspace_id)
            if workspace_id is not None
            else await self.admission.acquire_for_request(tool_name)
        )

        try:
            return await call_next(context)
        finally:
            lease.release()

    async def on_read_resource(
        self,
        context: MiddlewareContext[mt.ReadResourceRequestParams],
        call_next: CallNext[mt.ReadResourceRequestParams, ResourceResult],
    ) -> ResourceResult:
        lease = self.admission.acquire_resource(context.message.uri)
        try:
            return await call_next(context)
        finally:
            lease.release()


__all__ = [
    "CapacitySettings",
    "ForgeMcpAdmissionStateError",
    "ForgeMcpCapacityError",
    "ForgeMcpCapacityProfileError",
    "ForgeMcpCapacityMiddleware",
    "McpCapacityAdmission",
    "TOOL_RESOURCE_CLASSES",
    "ToolResourceClass",
    "WORKSPACE_FIFO_TOOLS",
]
