"""Crash-safe cross-process admission for Forge MCP tool calls."""

from __future__ import annotations

import asyncio
import fcntl
import os
import stat
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import mcp.types as mt
from contextunity.core.exceptions import ContextUnityError, register_error
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

from contextunity.forge.mcp.admission_queue import (
    acquire_generic_global,
    claim_snapshot_global,
    complete_snapshot_ticket_cleanup,
    discard_snapshot_ticket,
    enqueue_snapshot_ticket,
)

if TYPE_CHECKING:
    from contextunity.forge.config import ForgeConfig


class ToolResourceClass(StrEnum):
    STANDARD = "standard"
    HEAVY = "heavy"
    LONG_POLL = "long-poll"


TOOL_RESOURCE_CLASSES = MappingProxyType(
    {
        "get_doc_job_status": ToolResourceClass.STANDARD,
        "enqueue_doc_delete": ToolResourceClass.STANDARD,
        "enqueue_doc_refresh": ToolResourceClass.STANDARD,
        "enqueue_doc_rename": ToolResourceClass.STANDARD,
        "traverse_cell_graph": ToolResourceClass.STANDARD,
        "search_docs": ToolResourceClass.STANDARD,
        "get_doc": ToolResourceClass.STANDARD,
        "code_map_build": ToolResourceClass.STANDARD,
        "code_map_query": ToolResourceClass.STANDARD,
        "code_map_explain": ToolResourceClass.STANDARD,
        "code_map_inspect": ToolResourceClass.STANDARD,
        "code_map_impact": ToolResourceClass.STANDARD,
        "code_map_overview": ToolResourceClass.STANDARD,
        "code_map_analyze": ToolResourceClass.STANDARD,
        "code_map_prove_removal": ToolResourceClass.HEAVY,
        "ast_grep_search": ToolResourceClass.HEAVY,
        "session_checkpoint": ToolResourceClass.STANDARD,
        "get_workspace_job_status": ToolResourceClass.STANDARD,
        "subscribe_workspace_job": ToolResourceClass.STANDARD,
        "read_workspace_job_events": ToolResourceClass.LONG_POLL,
        "acknowledge_workspace_job_events": ToolResourceClass.STANDARD,
        "worktree": ToolResourceClass.HEAVY,
    }
)


SNAPSHOT_QUERY_TOOLS: Final = frozenset(
    {
        "code_map_query",
        "code_map_explain",
        "code_map_inspect",
        "code_map_impact",
        "code_map_overview",
        "code_map_analyze",
    }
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
            runtime_dir=Path(config.mcp_runtime_dir),
            global_limit=config.mcp_capacity_global,
            heavy_limit=config.mcp_capacity_heavy,
            long_poll_limit=config.mcp_capacity_long_poll,
        )


_DIRECTORY_FLAGS: Final = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
_FILE_FLAGS: Final = os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW


def _capacity_profile(settings: CapacitySettings) -> bytes:
    return (
        f"v1:{settings.global_limit}:{settings.heavy_limit}:{settings.long_poll_limit}\n".encode()
    )


def _open_admission_directory(runtime_dir: Path) -> int:
    if not runtime_dir.is_absolute() or ".." in runtime_dir.parts:
        raise ForgeMcpAdmissionStateError()
    descriptor = os.open(Path(runtime_dir.anchor), _DIRECTORY_FLAGS)
    try:
        for component in runtime_dir.parts[1:]:
            try:
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
            except FileNotFoundError:
                try:
                    os.mkdir(component, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(component, _DIRECTORY_FLAGS, dir_fd=descriptor)
                metadata = os.fstat(child)
                if (
                    not stat.S_ISDIR(metadata.st_mode)
                    or metadata.st_uid != os.getuid()
                    or stat.S_IMODE(metadata.st_mode) != 0o700
                ):
                    os.close(child)
                    raise ForgeMcpAdmissionStateError()
            os.close(descriptor)
            descriptor = child
        metadata = os.fstat(descriptor)
        if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
            raise ForgeMcpAdmissionStateError()
        try:
            os.mkdir("mcp-admission", mode=0o700, dir_fd=descriptor)
        except FileExistsError:
            pass
        admission_fd = os.open("mcp-admission", _DIRECTORY_FLAGS, dir_fd=descriptor)
        metadata = os.fstat(admission_fd)
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o700
        ):
            os.close(admission_fd)
            raise ForgeMcpAdmissionStateError()
        return admission_fd
    except ForgeMcpAdmissionStateError:
        raise
    except OSError as error:
        raise ForgeMcpAdmissionStateError() from error
    finally:
        os.close(descriptor)


def _open_slot(directory_fd: int, name: str) -> int:
    created = False
    try:
        try:
            descriptor = os.open(
                name,
                _FILE_FLAGS | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=directory_fd,
            )
            created = True
        except FileExistsError:
            descriptor = os.open(name, _FILE_FLAGS, dir_fd=directory_fd)
        if created:
            os.fchmod(descriptor, 0o600)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            os.close(descriptor)
            raise ForgeMcpAdmissionStateError()
        return descriptor
    except ForgeMcpAdmissionStateError:
        raise
    except OSError as error:
        raise ForgeMcpAdmissionStateError() from error


def _acquire_slot(directory_fd: int, prefix: str, limit: int) -> int | None:
    for index in range(limit):
        descriptor = _open_slot(directory_fd, f"{prefix}-{index:02d}.lock")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(descriptor)
            continue
        except OSError as error:
            os.close(descriptor)
            raise ForgeMcpAdmissionStateError() from error
        return descriptor
    return None


def _assert_capacity_profile(directory_fd: int, settings: CapacitySettings) -> None:
    descriptor = _open_slot(directory_fd, "profile.lock")
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            os.lseek(descriptor, 0, os.SEEK_SET)
            existing = os.read(descriptor, 128)
            profile = _capacity_profile(settings)
            if not existing:
                os.write(descriptor, profile)
                return
            if existing != profile:
                raise ForgeMcpCapacityProfileError()
        except ForgeMcpCapacityProfileError:
            raise
        except OSError as error:
            raise ForgeMcpAdmissionStateError() from error
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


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
    """Acquire global and optional class slots without waiting."""

    def __init__(self, settings: CapacitySettings) -> None:
        self.settings = settings

    def initialize(self) -> None:
        """Bind this runtime namespace to its canonical capacity profile."""
        directory_fd = _open_admission_directory(self.settings.runtime_dir)
        try:
            _assert_capacity_profile(directory_fd, self.settings)
        finally:
            os.close(directory_fd)

    def acquire(self, tool_name: str) -> AdmissionLease:
        if sys.platform != "linux":
            raise ForgeMcpAdmissionStateError()
        resource_class = TOOL_RESOURCE_CLASSES.get(tool_name)
        if resource_class is None:
            raise ForgeMcpAdmissionStateError()
        directory_fd = _open_admission_directory(self.settings.runtime_dir)
        descriptors: list[int] = []
        try:
            _assert_capacity_profile(directory_fd, self.settings)
            global_descriptor = acquire_generic_global(
                directory_fd,
                lambda: _acquire_slot(directory_fd, "global", self.settings.global_limit),
                ForgeMcpAdmissionStateError,
            )
            if global_descriptor is None:
                raise ForgeMcpCapacityError()
            descriptors.append(global_descriptor)
            if resource_class is ToolResourceClass.STANDARD:
                return AdmissionLease(descriptors)
            if resource_class is ToolResourceClass.HEAVY:
                class_descriptor = _acquire_slot(directory_fd, "heavy", self.settings.heavy_limit)
                if class_descriptor is None:
                    AdmissionLease(descriptors).release()
                    raise ForgeMcpCapacityError()
                descriptors.append(class_descriptor)
            elif resource_class is ToolResourceClass.LONG_POLL:
                class_descriptor = _acquire_slot(
                    directory_fd,
                    "long-poll",
                    self.settings.long_poll_limit,
                )
                if class_descriptor is None:
                    AdmissionLease(descriptors).release()
                    raise ForgeMcpCapacityError()
                descriptors.append(class_descriptor)
            return AdmissionLease(descriptors)
        except BaseException:
            AdmissionLease(descriptors).release()
            raise
        finally:
            os.close(directory_fd)

    async def acquire_for_request(self, tool_name: str) -> AdmissionLease:
        if tool_name not in SNAPSHOT_QUERY_TOOLS:
            return self.acquire(tool_name)
        if sys.platform != "linux":
            raise ForgeMcpAdmissionStateError()
        delay = 0.01
        ticket: str | None = None
        try:
            while True:
                directory_fd = _open_admission_directory(self.settings.runtime_dir)
                try:
                    _assert_capacity_profile(directory_fd, self.settings)
                    if ticket is None:
                        ticket = enqueue_snapshot_ticket(directory_fd, ForgeMcpAdmissionStateError)
                    if ticket is not None:
                        global_descriptor = claim_snapshot_global(
                            directory_fd,
                            ticket,
                            lambda: _acquire_slot(
                                directory_fd,
                                "global",
                                self.settings.global_limit,
                            ),
                            ForgeMcpAdmissionStateError,
                        )
                        if global_descriptor is not None:
                            ticket = None
                            return AdmissionLease([global_descriptor])
                finally:
                    os.close(directory_fd)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 0.1)
        finally:
            if ticket is not None:
                ticket_name = ticket

                def discard() -> bool:
                    directory_fd = _open_admission_directory(self.settings.runtime_dir)
                    try:
                        _assert_capacity_profile(directory_fd, self.settings)
                        return discard_snapshot_ticket(
                            directory_fd,
                            ticket_name,
                            ForgeMcpAdmissionStateError,
                        )
                    finally:
                        os.close(directory_fd)

                await complete_snapshot_ticket_cleanup(discard)


class ForgeMcpCapacityMiddleware(Middleware):
    """Hold cross-process admission until a tool fully terminates."""

    def __init__(self, admission: McpCapacityAdmission) -> None:
        self.admission = admission

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        tool_name = getattr(context.message, "name", "") or ""
        lease = await self.admission.acquire_for_request(tool_name)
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
    "SNAPSHOT_QUERY_TOOLS",
    "TOOL_RESOURCE_CLASSES",
    "ToolResourceClass",
]
