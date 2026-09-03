"""Bounded request deadlines and cancellation for local workspace operations."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from collections.abc import Callable, Coroutine
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal, cast

from . import checkpoint_support, constants, workspace_git
from .contracts import _ChangedPath
from .exceptions import LocalEvidenceQueryTimeoutError
from .identity import LocalWorkspace, run_git

if TYPE_CHECKING:
    from .code_map_verification import VerifiedGeneration
    from .contracts import CodeMapStaleResult

_QUERY_DEADLINE_SECONDS = 30.0
_QUERY_PROGRESS_OPCODES = 1_000
_parse_changed_status = cast(
    Callable[[bytes], list[_ChangedPath]], getattr(checkpoint_support, "_parse_git_status")
)
_changed_set_fingerprint = cast(
    Callable[[LocalWorkspace, bytes, list[_ChangedPath]], str],
    getattr(checkpoint_support, "_checkpoint_changed_set_fingerprint"),
)
_MAX_CHANGED_SET_GIT_BYTES = cast(int, getattr(constants, "_MAX_CHECKPOINT_GIT_BYTES"))
_CODE_MAP_SOURCE_SUFFIXES = cast(frozenset[str], getattr(constants, "_SOURCE_SUFFIXES"))


@dataclass(frozen=True)
class ChangedSetSelection:
    """One bounded Git changed-set projection shared by checkpoint and Code Map reads."""

    changed: list[_ChangedPath]
    changed_set_fingerprint: str
    selected_paths: list[str]
    unowned_paths: list[str]


def is_code_map_source_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return bool(
        parts
        and parts[0] in {"packages", "services", "extensions"}
        and PurePosixPath(path).suffix.lower() in _CODE_MAP_SOURCE_SUFFIXES
    )


def collect_changed_set(
    workspace: LocalWorkspace,
    *,
    expected: set[str],
    include_untracked: bool,
    run_git_operation: Callable[..., bytes] = run_git,
) -> ChangedSetSelection:
    """Read and classify the bounded Git changed set without a public-facade dependency."""
    status_args = [
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all" if include_untracked else "--untracked-files=no",
    ]
    changed_bytes = run_git_operation(
        workspace.root,
        *status_args,
        max_output_bytes=_MAX_CHANGED_SET_GIT_BYTES,
    )
    changed = _parse_changed_status(changed_bytes)
    fingerprint = _changed_set_fingerprint(workspace, changed_bytes, changed)
    all_paths = sorted(
        {
            candidate
            for change in changed
            for candidate in (change.path, change.original_path)
            if candidate is not None
        }
    )
    return ChangedSetSelection(
        changed=changed,
        changed_set_fingerprint=fingerprint,
        selected_paths=[path for path in all_paths if not expected or path in expected],
        unowned_paths=[path for path in all_paths if expected and path not in expected],
    )


class QueryDeadline:
    """Interrupt only the SQLite connection owned by one Code Map request."""

    def __init__(self) -> None:
        self._deadline = time.monotonic() + _QUERY_DEADLINE_SECONDS
        self.expired = False
        self.cancelled = False

    def progress(self) -> int:
        if self.remaining_seconds() == 0.0:
            self.expired = True
            return 1
        return 0

    def remaining_seconds(self) -> float:
        """Return the nonnegative duration left in this request's budget."""
        if self.cancelled:
            return 0.0
        return max(0.0, self._deadline - time.monotonic())

    def require_remaining(self) -> None:
        """Fail before beginning another request stage after its shared budget elapsed."""
        if self.progress():
            raise LocalEvidenceQueryTimeoutError()


class QueryRequest:
    """Keep cancellation and owned resources local to one offloaded workspace request."""

    def __init__(self) -> None:
        self.deadline = QueryDeadline()
        self._connection: sqlite3.Connection | None = None
        self._processes: set[object] = set()
        self._lock = threading.Lock()

    def bind(self, connection: sqlite3.Connection) -> None:
        with self._lock:
            self._connection = connection
            cancelled = self.deadline.cancelled
        if cancelled:
            connection.interrupt()

    def unbind(self, connection: sqlite3.Connection) -> None:
        with self._lock:
            if self._connection is connection:
                self._connection = None

    def bind_process(self, process: object) -> None:
        with self._lock:
            self._processes.add(process)
            cancelled = self.deadline.cancelled
        if cancelled:
            self._terminate(process)

    def unbind_process(self, process: object) -> None:
        with self._lock:
            self._processes.discard(process)

    @staticmethod
    def _terminate(process: object) -> None:
        poll = getattr(process, "poll", None)
        terminate = getattr(process, "terminate", None)
        if not callable(poll) or not callable(terminate) or poll() is not None:
            return
        with suppress(OSError):
            terminate()

    def cancel(self) -> None:
        with self._lock:
            self.deadline.cancelled = True
            connection = self._connection
            processes = tuple(self._processes)
        if connection is not None:
            connection.interrupt()
        for process in processes:
            self._terminate(process)


@dataclass(frozen=True, slots=True)
class VerifiedGenerationPreflight:
    """Carry one verified generation into the request worker activation boundary."""

    generation: VerifiedGeneration
    kind: Literal["verified_generation"] = "verified_generation"


@dataclass(frozen=True, slots=True)
class TerminalStalePreflight:
    """Stop a request with its existing typed stale projection before worker admission."""

    result: CodeMapStaleResult
    kind: Literal["terminal_stale"] = "terminal_stale"


PreflightOutcome = VerifiedGenerationPreflight | TerminalStalePreflight


_REQUEST_CONTROL: ContextVar[QueryRequest | None] = ContextVar(
    "code_map_query_request_control", default=None
)
_ACTIVE_REQUESTS: dict[tuple[type[int] | type[str], str], QueryRequest] = {}
_ACTIVE_REQUESTS_LOCK = threading.Lock()


CURRENT_DEADLINE: ContextVar[QueryDeadline | None] = ContextVar(
    "code_map_query_deadline", default=None
)


def _request_git_tracking() -> tuple[Callable[[object], None], Callable[[object], None]]:
    """Bind Git children to the request active in the inherited worker context."""
    request = _REQUEST_CONTROL.get()
    if request is None:
        return lambda _process: None, lambda _process: None
    return request.bind_process, request.unbind_process


workspace_git.configure_process_tracking(provider=_request_git_tracking)


def _in_mcp_request() -> bool:
    """Preserve MCP's cancellation response ownership after local worker cleanup."""
    return _current_request_key() is not None


def _request_key(request_id: object) -> tuple[type[int] | type[str], str] | None:
    """Normalize only MCP's scalar request identifiers for the local registry."""
    if isinstance(request_id, (int, str)) and not isinstance(request_id, bool):
        return type(request_id), str(request_id)
    return None


def _current_request_key() -> tuple[type[int] | type[str], str] | None:
    """Read FastMCP's public current request context without transport coupling."""
    from fastmcp.server.dependencies import get_context

    try:
        context = get_context()
    except RuntimeError:
        return None
    request_context = context.request_context
    return None if request_context is None else _request_key(request_context.request_id)


def cancel_workspace_request(request_id: object) -> None:
    """Synchronously cancel resources registered for one FastMCP request ID."""
    key = _request_key(request_id)
    if key is None:
        return
    with _ACTIVE_REQUESTS_LOCK:
        request = _ACTIVE_REQUESTS.get(key)
    if request is not None:
        request.cancel()


async def run_code_map_request(
    operation: Callable[..., object], /, *args: object, **kwargs: object
) -> object:
    """Compatibility alias for the shared workspace cancellation boundary."""
    return await run_workspace_request(operation, *args, **kwargs)


def workspace_request_cancelled() -> bool:
    """Return whether the current offloaded workspace request received cancellation."""
    request = _REQUEST_CONTROL.get()
    return request is not None and request.deadline.cancelled


def require_workspace_request_remaining() -> None:
    """Apply the current request's owned deadline when synchronous work has one."""
    request = _REQUEST_CONTROL.get()
    if request is not None:
        if workspace_request_cancelled():
            raise LocalEvidenceQueryTimeoutError()
        request.deadline.require_remaining()


def register_workspace_subprocess(process: object) -> None:
    """Attach a fixed-argv subprocess to the current request cancellation owner."""
    request = _REQUEST_CONTROL.get()
    if request is not None:
        request.bind_process(process)


def unregister_workspace_subprocess(process: object) -> None:
    """Detach a subprocess after its worker has waited for termination."""
    request = _REQUEST_CONTROL.get()
    if request is not None:
        request.unbind_process(process)


async def run_workspace_request(
    operation: Callable[..., object],
    /,
    *args: object,
    verified_generation: object | None = None,
    **kwargs: object,
) -> object:
    """Run one sync workspace operation with a fresh, owned request budget."""
    return await _run_workspace_request(
        None, operation, *args, verified_generation=verified_generation, **kwargs
    )


async def run_workspace_request_with_preflight(
    preflight: Callable[[QueryRequest], Coroutine[object, object, PreflightOutcome]],
    operation: Callable[..., object],
    /,
    *args: object,
    **kwargs: object,
) -> object:
    """Run verification and its workspace operation under one request budget."""
    return await _run_workspace_request(preflight, operation, *args, **kwargs)


async def _run_workspace_request(
    preflight: Callable[[QueryRequest], Coroutine[object, object, PreflightOutcome]] | None,
    operation: Callable[..., object],
    /,
    *args: object,
    verified_generation: object | None = None,
    **kwargs: object,
) -> object:
    """Finish cancelled sync workspace work before MCP admission can be released."""
    request = QueryRequest()
    token = _REQUEST_CONTROL.set(request)
    request_key = _current_request_key()
    if request_key is not None:
        with _ACTIVE_REQUESTS_LOCK:
            _ACTIVE_REQUESTS[request_key] = request
    try:
        from . import code_map_verification

        if preflight is not None:
            verification = asyncio.create_task(preflight(request))
            try:
                outcome = await asyncio.shield(verification)
            except asyncio.CancelledError as cancellation:
                request.cancel()
                while not verification.done():
                    try:
                        await asyncio.shield(verification)
                    except asyncio.CancelledError:
                        continue
                    except BaseException:
                        break
                try:
                    verification.result()
                except BaseException as error:
                    if _in_mcp_request():
                        raise cancellation
                    raise LocalEvidenceQueryTimeoutError() from error
                if _in_mcp_request():
                    raise cancellation
                raise LocalEvidenceQueryTimeoutError() from cancellation
            if isinstance(outcome, TerminalStalePreflight):
                return outcome.result
            request.deadline.require_remaining()
            generation_token = code_map_verification.activate(outcome.generation)
        elif verified_generation is not None:
            request.deadline.require_remaining()
            generation_token = code_map_verification.activate(
                cast("code_map_verification.VerifiedGeneration", verified_generation)
            )
        else:
            request.deadline.require_remaining()
            generation_token = None
        try:
            worker = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
        finally:
            if generation_token is not None:
                code_map_verification.deactivate(generation_token)
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError as cancellation:
            request.cancel()
            while not worker.done():
                try:
                    await asyncio.shield(worker)
                except asyncio.CancelledError:
                    continue
                except BaseException:
                    break
            if _in_mcp_request():
                raise cancellation
            raise LocalEvidenceQueryTimeoutError() from cancellation
    finally:
        if request_key is not None:
            with _ACTIVE_REQUESTS_LOCK:
                _ACTIVE_REQUESTS.pop(request_key, None)
        _REQUEST_CONTROL.reset(token)
