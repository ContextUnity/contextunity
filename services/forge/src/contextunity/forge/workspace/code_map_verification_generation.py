"""Async Code Map generation verification and singleflight ownership."""

from __future__ import annotations

import asyncio
import fcntl
import os
import time
from collections.abc import Callable
from typing import Protocol, TypeVar

from .code_map_request import QueryRequest
from .code_map_verification_database import (
    LOCK_NAME,
    DatabaseGeneration,
    VerifiedGeneration,
    open_cache_directory,
    open_owned_file,
)
from .code_map_verification_receipts import (
    captured_generation,
    cleanup_receipt_temps,
    publish_receipt,
    reuse_receipt,
    verify_database,
)
from .exceptions import LocalEvidenceUnavailableError
from .identity import LocalWorkspace

LOCK_WAIT_SECONDS = 2.0
LOCK_POLL_SECONDS = 0.02
_COALESCED_WAIT_POLL_SECONDS = 0.05
_Result = TypeVar("_Result")
_INFLIGHT: dict[str, asyncio.Task[VerifiedGeneration]] = {}


def _release_inflight(workspace_id: str, task: asyncio.Task[VerifiedGeneration]) -> None:
    """Discard a completed shared task even after every caller has stopped waiting."""
    if _INFLIGHT.get(workspace_id) is task:
        _INFLIGHT.pop(workspace_id, None)
    if not task.cancelled():
        _ = task.exception()


class GenerationCapture(Protocol):
    def __call__(
        self, workspace: LocalWorkspace, *, check: Callable[[], None] | None = None
    ) -> tuple[tuple[str, str], DatabaseGeneration]: ...


class GenerationVerifier(Protocol):
    def __call__(
        self,
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration: ...


async def _acquire_lock(directory: int, *, check: Callable[[], None] | None = None) -> int:
    """Acquire one advisory lock with cancellable, bounded nonblocking polling."""
    descriptor = open_owned_file(directory, LOCK_NAME, os.O_RDWR | os.O_CREAT)
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        if check is not None:
            check()
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return descriptor
        except BlockingIOError:
            if time.monotonic() >= deadline:
                os.close(descriptor)
                raise LocalEvidenceUnavailableError("Code Map verification lock is unavailable")
            await asyncio.sleep(LOCK_POLL_SECONDS)
        except BaseException:
            os.close(descriptor)
            raise


async def _await_owned(task: asyncio.Task[_Result]) -> _Result:
    """Do not release verifier ownership while an offloaded validation still runs."""
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
        raise


async def _await_coalesced(
    task: asyncio.Task[VerifiedGeneration], request: QueryRequest | None
) -> VerifiedGeneration:
    """Await shared validation; enforce this caller's deadline without cancelling it."""
    if request is None:
        return await _await_owned(task)
    deadline = request.deadline
    while not task.done():
        deadline.require_remaining()
        await asyncio.wait(
            {task}, timeout=min(_COALESCED_WAIT_POLL_SECONDS, deadline.remaining_seconds())
        )
    return await _await_owned(task)


async def _call_capture(
    capture: GenerationCapture, workspace: LocalWorkspace, check: Callable[[], None] | None
) -> tuple[tuple[str, str], DatabaseGeneration]:
    if check is None:
        return await asyncio.to_thread(capture, workspace)
    return await asyncio.to_thread(capture, workspace, check=check)


async def _verify_shared(
    workspace: LocalWorkspace,
    captured_revision: tuple[str, str],
    captured_database: DatabaseGeneration,
    *,
    capture: GenerationCapture = captured_generation,
    verifier: GenerationVerifier = verify_database,
) -> VerifiedGeneration:
    """Verify a generation under a task-owned deadline shared by all callers."""
    request = QueryRequest()
    check = request.deadline.require_remaining
    directory = open_cache_directory(workspace)
    try:
        reused = await asyncio.to_thread(
            reuse_receipt,
            workspace,
            directory,
            captured_revision,
            captured_database,
            check=check,
            request=request,
        )
        if reused is not None:
            return reused
        lock = await _acquire_lock(directory, check=check)
        try:
            cleanup_receipt_temps(directory, check=check)
            revision, generation = await _call_capture(capture, workspace, check)
            reused = await asyncio.to_thread(
                reuse_receipt,
                workspace,
                directory,
                revision,
                generation,
                check=check,
                request=request,
            )
            if reused is not None:
                return reused
            validation = asyncio.create_task(
                asyncio.to_thread(
                    verifier, workspace, revision, generation, check=check, request=request
                )
            )
            verified = await _await_owned(validation)
            final_revision, final_generation = await _call_capture(capture, workspace, check)
            if final_revision != revision or final_generation != generation:
                raise LocalEvidenceUnavailableError("Code Map changed during verification")
            if verified.source_current:
                await asyncio.to_thread(publish_receipt, directory, verified, check=check)
            return verified
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            os.close(lock)
    finally:
        os.close(directory)


async def verify(
    workspace: LocalWorkspace,
    *,
    capture: GenerationCapture = captured_generation,
    verifier: GenerationVerifier = verify_database,
    check: Callable[[], None] | None = None,
    request: QueryRequest | None = None,
) -> VerifiedGeneration:
    """Capture source for every caller and safely coalesce exact validation."""
    if check is not None:
        check()
    revision, generation = await _call_capture(capture, workspace, check)
    task = _INFLIGHT.get(workspace.workspace_id)
    if task is None or task.done():
        task = asyncio.create_task(
            _verify_shared(
                workspace,
                revision,
                generation,
                capture=capture,
                verifier=verifier,
            )
        )
        _INFLIGHT[workspace.workspace_id] = task
        task.add_done_callback(
            lambda completed: _release_inflight(workspace.workspace_id, completed)
        )
    try:
        certificate = await _await_coalesced(task, request)
    finally:
        if task.done() and _INFLIGHT.get(workspace.workspace_id) is task:
            _INFLIGHT.pop(workspace.workspace_id, None)
    if certificate.source_revision != revision or certificate.database_generation != generation:
        return await verify(
            workspace, capture=capture, verifier=verifier, check=check, request=request
        )
    return certificate


def reset() -> None:
    """Test-only reset of process-local singleflight ownership."""
    _INFLIGHT.clear()
