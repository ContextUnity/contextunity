"""Deadline ownership regressions for Code Map verification receipt reuse."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from contextunity.forge.workspace.code_map_verification_database import (
    DatabaseGeneration,
    VerifiedGeneration,
)
from contextunity.forge.workspace.code_map_verification_generation import (
    GenerationCapture,
    GenerationVerifier,
)
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", "verification-deadline")


def _prepare(root: Path) -> LocalWorkspace:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    source = root / "services/demo/worker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None: pass\n", encoding="utf-8")
    workspace = _workspace(root)
    index_builder.build(root, code_map_currentness.index_database(workspace), force=True)
    return workspace


@pytest.mark.asyncio
async def test_cancelled_leader_leaves_shared_verification_for_follower(
    tmp_path: Path,
) -> None:
    """A cancelled leader leaves its shared verification available to a follower."""
    from contextunity.forge.workspace import code_map_verification_generation
    from contextunity.forge.workspace.code_map_request import QueryRequest
    from contextunity.forge.workspace.code_map_verification_receipts import (
        captured_generation,
        verify_database,
    )
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    workspace = _prepare(tmp_path)
    entered = threading.Event()
    release = threading.Event()
    capture: GenerationCapture = captured_generation

    def verify_after_release(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        entered.set()
        assert release.wait(timeout=5)
        return verify_database(workspace, revision, generation, check=check, request=request)

    verifier: GenerationVerifier = verify_after_release
    leader_request = QueryRequest()
    leader = asyncio.create_task(
        code_map_verification_generation.verify(
            workspace,
            capture=capture,
            verifier=verifier,
            check=leader_request.deadline.require_remaining,
            request=leader_request,
        )
    )
    assert await asyncio.to_thread(entered.wait, 5)
    follower_request = QueryRequest()
    follower = asyncio.create_task(
        code_map_verification_generation.verify(
            workspace,
            capture=capture,
            verifier=verifier,
            check=follower_request.deadline.require_remaining,
            request=follower_request,
        )
    )
    leader_request.cancel()
    try:
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await leader
    finally:
        release.set()

    assert (await follower).source_current
    assert (
        await code_map_verification_generation.verify(workspace, capture=capture, verifier=verifier)
    ).source_current


@pytest.mark.asyncio
async def test_cancelled_lone_waiter_cleans_up_failed_task_for_retry(tmp_path: Path) -> None:
    """A retry starts fresh after the cancelled lone waiter's shared task fails."""
    from contextunity.forge.workspace import code_map_verification_generation
    from contextunity.forge.workspace.code_map_request import QueryRequest
    from contextunity.forge.workspace.code_map_verification_receipts import (
        captured_generation,
        verify_database,
    )
    from contextunity.forge.workspace.exceptions import (
        LocalEvidenceQueryTimeoutError,
        LocalEvidenceUnavailableError,
    )

    workspace = _prepare(tmp_path)
    entered = threading.Event()
    release = threading.Event()
    failed = threading.Event()
    capture: GenerationCapture = captured_generation

    def fail_after_release(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        del workspace, revision, generation, check, request
        entered.set()
        assert release.wait(timeout=5)
        failed.set()
        raise LocalEvidenceUnavailableError("verification failed")

    verifier: GenerationVerifier = fail_after_release
    leader_request = QueryRequest()
    leader = asyncio.create_task(
        code_map_verification_generation.verify(
            workspace,
            capture=capture,
            verifier=verifier,
            check=leader_request.deadline.require_remaining,
            request=leader_request,
        )
    )
    assert await asyncio.to_thread(entered.wait, 5)
    leader_request.cancel()
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await leader
    release.set()
    assert await asyncio.to_thread(failed.wait, 5)
    await asyncio.sleep(0)

    assert (
        await code_map_verification_generation.verify(
            workspace,
            capture=capture,
            verifier=verify_database,
        )
    ).source_current


@pytest.mark.asyncio
async def test_public_verification_caps_coalesced_wait_to_remaining_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A coalesced public verification wait never exceeds its request budget."""
    from contextunity.forge.workspace import code_map_request, code_map_verification_generation
    from contextunity.forge.workspace.code_map_verification_receipts import (
        captured_generation,
        verify_database,
    )
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    cancelled_request = code_map_request.QueryRequest()
    cancelled_request.cancel()
    assert cancelled_request.deadline.remaining_seconds() == 0.0
    assert cancelled_request.deadline.progress() == 1
    assert cancelled_request.deadline.expired

    workspace = _prepare(tmp_path)
    request = code_map_request.QueryRequest()
    entered = threading.Event()
    release = threading.Event()
    observed_timeouts: list[float | None] = []
    observed_wait_tasks: list[set[asyncio.Task[VerifiedGeneration]]] = []
    real_wait = asyncio.wait

    def verify_after_release(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: code_map_request.QueryRequest | None = None,
    ) -> VerifiedGeneration:
        entered.set()
        assert release.wait(timeout=5)
        return verify_database(workspace, revision, generation, check=check, request=request)

    async def capture_wait(
        tasks: set[asyncio.Task[VerifiedGeneration]], *, timeout: float | None = None
    ) -> tuple[set[asyncio.Task[VerifiedGeneration]], set[asyncio.Task[VerifiedGeneration]]]:
        observed_timeouts.append(timeout)
        observed_wait_tasks.append(tasks)
        return await real_wait(tasks, timeout=timeout)

    remaining_values = iter((0.01, 0.0, 0.0))

    def sub_poll_remaining() -> float:
        return next(remaining_values)

    monkeypatch.setattr(request.deadline, "remaining_seconds", sub_poll_remaining)
    monkeypatch.setattr(code_map_verification_generation.asyncio, "wait", capture_wait)

    verification = asyncio.create_task(
        code_map_verification_generation.verify(
            workspace,
            capture=captured_generation,
            verifier=verify_after_release,
            request=request,
        )
    )
    assert await asyncio.to_thread(entered.wait, 5)

    shared_task: asyncio.Task[VerifiedGeneration] | None = None
    try:
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await verification
        assert observed_timeouts == [0.0]
        assert len(observed_wait_tasks) == 1
        shared_task = next(iter(observed_wait_tasks[0]))
        assert not shared_task.cancelled()
    finally:
        release.set()
        if shared_task is not None:
            assert (await shared_task).source_current
