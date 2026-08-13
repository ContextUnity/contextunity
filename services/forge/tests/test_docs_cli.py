"""Generic Forge documentation CLI and worker adapter tests."""

from __future__ import annotations

import ast
import asyncio
import inspect
import multiprocessing
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest


def _hold_worker_lock(
    path: str,
    ready: Any,
    release: Any,
) -> None:
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock

    with ForgeWorkerLock(Path(path), owner_contract="active-process"):
        ready.set()
        assert release.wait(15)


def _hold_worker_lock_and_capacity(path: str, runtime_dir: str, ready: Any) -> None:
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
    from contextunity.forge.mcp.capacity import CapacitySettings, McpCapacityAdmission

    admission = McpCapacityAdmission(CapacitySettings(Path(runtime_dir), 1, 1, 1))
    lease = admission.acquire("get_doc_job_status")
    try:
        with ForgeWorkerLock(Path(path), owner_contract="active-process"):
            ready.set()
            while True:
                time.sleep(1)
    finally:
        lease.release()


def test_docs_delete_and_rename_commands_enqueue_metadata_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.cli import docs

    calls: list[tuple[str, object]] = []

    def enqueue_delete(paths: list[str]) -> dict[str, str]:
        calls.append(("delete", paths))
        return {"job_id": "job-1", "status": "queued"}

    def enqueue_rename(old: str, replacement: str) -> dict[str, str]:
        calls.append(("rename", (old, replacement)))
        return {"job_id": "job-2", "status": "queued"}

    monkeypatch.setattr(docs, "enqueue_doc_delete_job", enqueue_delete)
    monkeypatch.setattr(docs, "enqueue_doc_rename_job", enqueue_rename)
    monkeypatch.setattr(docs, "_print_json", lambda _value: None)

    docs._delete_command(["docs/old.md"])
    docs._rename_command("docs/old.md", ["contextunity/docs/new.md"])

    assert calls == [
        ("delete", ["docs/old.md"]),
        ("rename", ("docs/old.md", "contextunity/docs/new.md")),
    ]


@pytest.mark.parametrize("job_id", ["not-a-uuid", "x" * 4096])
def test_status_rejects_malformed_or_oversized_id_before_database_access(
    job_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.cli import docs
    from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError

    monkeypatch.setattr(
        docs,
        "get_doc_job_status",
        lambda _job_id: (_ for _ in ()).throw(ForgeLabInvalidArgumentError("invalid")),
    )

    with pytest.raises(ForgeLabInvalidArgumentError):
        docs._status_command(job_id)


def test_forge_entrypoint_routes_jobs_to_operational_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    from contextunity.forge import __main__ as forge_main

    calls: list[str] = []
    monkeypatch.setattr(sys, "argv", ["contextunity-forge", "jobs", "worker", "--once"])
    monkeypatch.setattr(forge_main, "_run_cli", lambda: calls.append("cli"))
    monkeypatch.setattr(forge_main, "_run_http", lambda: calls.append("http"))

    forge_main.main()

    assert calls == ["cli"]


def test_direct_forge_stdio_subprocess_is_rejected() -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "contextunity.forge", "mcp"],
        env=os.environ.copy(),
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0
    assert b"contextunity local mcp" in completed.stderr


def _public_run_references_local_stdio(source: str) -> bool:
    tree = ast.parse(source)
    return any(
        node for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == "local_mcp"
    )


def test_entrypoint_only_guard_rejects_public_stdio_delegation_mutation() -> None:
    from contextunity.forge.mcp import server

    assert not _public_run_references_local_stdio(inspect.getsource(server.run))


def test_entrypoint_only_guard_kills_named_local_mcp_mutation() -> None:
    mutated = """\
def run(transport='stdio'):
    if transport == 'stdio':
        local_mcp.run('stdio')
"""

    assert _public_run_references_local_stdio(mutated)


@pytest.mark.asyncio
async def test_run_worker_once_delegates_only_to_generic_runner(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.identity import LocalWorkspace

    calls: list[tuple[object, str, object, str | None, object]] = []

    async def run_once(
        repository: object,
        workspace_id: str,
        registry: object,
        *,
        owner: str | None = None,
        active_guard: object = None,
    ) -> bool:
        calls.append((repository, workspace_id, registry, owner, active_guard))
        return True

    monkeypatch.setattr(jobs_worker, "run_forge_job_once", run_once)
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    workspace = LocalWorkspace(tmp_path, tmp_path, cache, "workspace-1")
    registry = ForgeJobRegistry()

    assert await jobs_worker.run_worker_once(
        job_repository=repository,
        job_workspace=workspace,
        job_registry=registry,
        job_owner="worker-1",
    )
    assert len(calls) == 1
    assert calls[0][:4] == (repository, "workspace-1", registry, "worker-1")
    assert callable(calls[0][4])


def test_once_worker_lock_wait_is_bounded(tmp_path: Path) -> None:
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock

    path = tmp_path / "worker.lock"
    with ForgeWorkerLock(path):
        with pytest.raises(TimeoutError, match="Timed out"):
            with ForgeWorkerLock(path, timeout_seconds=0.01):
                pytest.fail("contending worker unexpectedly acquired the lock")


@pytest.mark.asyncio
async def test_once_worker_exits_with_typed_failure_when_canonical_lock_is_held(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    workspace = LocalWorkspace(tmp_path, tmp_path, cache, "workspace-1")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", lambda _workspace: repository)

    class ShortTimeoutWorkerLock(ForgeWorkerLock):
        def __init__(
            self,
            path: Path,
            *,
            timeout_seconds: float | None = None,
            owner_contract: str | None = None,
        ) -> None:
            assert timeout_seconds == 5.0
            super().__init__(
                path,
                timeout_seconds=0.05,
                owner_contract=owner_contract,
            )

    monkeypatch.setattr(jobs_worker, "ForgeWorkerLock", ShortTimeoutWorkerLock)
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release = context.Event()
    holder = context.Process(
        target=_hold_worker_lock,
        args=(str(cache / "forge-jobs-worker.lock"), ready, release),
    )
    holder.start()
    assert ready.wait(15)
    try:
        with pytest.raises(TimeoutError, match="Timed out waiting for the Forge jobs worker lock"):
            await asyncio.wait_for(
                jobs_worker.run_worker(once=True, poll_seconds=0.05),
                timeout=0.5,
            )
    finally:
        release.set()
        holder.join(15)
        assert holder.exitcode == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("poll_seconds", [0.0, 60.1, float("inf"), float("nan")])
async def test_generic_worker_rejects_unbounded_poll_intervals(poll_seconds: float) -> None:
    from contextunity.forge.jobs import worker as jobs_worker

    with pytest.raises(ValueError, match="poll_seconds"):
        await jobs_worker.run_worker(once=True, poll_seconds=poll_seconds)


@pytest.mark.asyncio
async def test_generic_worker_failure_uses_poll_backoff_and_preserves_rollout_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", lambda _workspace: repository)
    lock_paths: list[tuple[Path, float | None]] = []

    class Lock:
        def __init__(self, path: Path, *, timeout_seconds: float | None = None) -> None:
            lock_paths.append((path, timeout_seconds))

        def __enter__(self) -> None:
            return None

        def acquire(self) -> None:
            return None

        def try_acquire(self) -> bool:
            return True

        def release(self) -> None:
            return None

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr(jobs_worker, "ForgeWorkerLock", Lock)
    attempts = 0

    async def run_once(*_args: object, **_kwargs: object) -> bool:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("storage unavailable")
        return False

    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr(jobs_worker, "run_worker_once", run_once)
    monkeypatch.setattr(jobs_worker.asyncio, "sleep", sleep)

    await jobs_worker.run_worker(once=True, poll_seconds=0.25)

    assert sleeps == [0.1]
    assert lock_paths == [(cache / "forge-jobs-worker.lock", 5.0)]


@pytest.mark.asyncio
async def test_worker_sleeps_until_next_durable_readiness_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    workspace = LocalWorkspace(tmp_path, tmp_path, cache, "workspace-1")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(jobs_worker, "workspace_instance_is_current", lambda _workspace: True)
    monkeypatch.setattr(jobs_worker.time, "time", lambda: 100.0)
    from contextunity.forge.jobs import repository_admission, repository_claims

    monkeypatch.setattr(repository_admission.time, "time", lambda: 100.0)
    monkeypatch.setattr(repository_claims.time, "time", lambda: 100.0)
    repository.enqueue(
        workspace_id="workspace-1",
        kind="workspace.code_map.refresh.v1",
        resource_key="workspace-1",
        revision="revision-1",
        payload={},
        policy=EnqueuePolicy(quiet_delay_seconds=0.05, max_delay_seconds=0.05),
    )

    class Lock:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def acquire(self) -> None:
            return None

        def try_acquire(self) -> bool:
            return True

        def release(self) -> None:
            pass

    monkeypatch.setattr(jobs_worker, "ForgeWorkerLock", Lock)
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)
        raise asyncio.CancelledError

    monkeypatch.setattr(jobs_worker.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await jobs_worker.run_worker(once=False, poll_seconds=1.0)
    assert sleeps == [pytest.approx(0.05)]


@pytest.mark.asyncio
async def test_worker_reports_ready_only_after_lock_ownership_and_activation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    workspace = LocalWorkspace(tmp_path, tmp_path, cache, "workspace-1")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(jobs_worker, "workspace_instance_is_current", lambda _workspace: True)
    running = repository.enqueue(
        workspace_id="workspace-1",
        kind="workspace.code_map.refresh.v1",
        resource_key="workspace-1",
        revision="revision-1",
        payload={},
    )
    assert repository.claim(workspace_id="workspace-1", owner="interrupted") is not None
    frames: list[str] = []
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    runtime_dir = cache / "mcp-runtime"
    holder = context.Process(
        target=_hold_worker_lock_and_capacity,
        args=(str(cache / "forge-jobs-worker.lock"), str(runtime_dir), ready),
    )
    holder.start()
    assert ready.wait(15)
    admission = McpCapacityAdmission(CapacitySettings(runtime_dir, 1, 1, 1))
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("get_doc_job_status")
    real_sleep = asyncio.sleep
    holder_killed = False

    async def sleep(_delay: float) -> None:
        nonlocal holder_killed
        frames.append("waited")
        if not holder_killed:
            assert holder.pid is not None
            os.kill(holder.pid, signal.SIGKILL)
            holder.join(15)
            assert holder.exitcode == -signal.SIGKILL
            lease = admission.acquire("get_doc_job_status")
            lease.release()
            holder_killed = True
        await real_sleep(0.01)

    active = True

    async def run_once(*_args: object, **_kwargs: object) -> bool:
        nonlocal active
        status = repository.status(workspace_id="workspace-1", job_id=running["job_id"])
        assert status["state"] == "queued"
        assert status["error_code"] == "worker_recovered"
        active = False
        return False

    monkeypatch.setattr(jobs_worker.asyncio, "sleep", sleep)
    monkeypatch.setattr(jobs_worker, "run_worker_once", run_once)
    try:
        await jobs_worker.run_worker(
            once=False,
            poll_seconds=0.05,
            active_guard=lambda: active,
            readiness=lambda state: frames.append(f"external:{state}"),
            on_active=lambda: frames.append("internal:activation+embedding"),
        )
    finally:
        if holder.is_alive():
            holder.kill()
            holder.join(15)

    assert frames[:3] == [
        "external:standby",
        "waited",
        "internal:activation+embedding",
    ]
    assert holder_killed
    assert "external:active" not in frames


@pytest.mark.asyncio
async def test_uncontended_worker_reports_active_only_after_internal_activation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    workspace = LocalWorkspace(tmp_path, tmp_path, cache, "workspace-1")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(jobs_worker, "workspace_instance_is_current", lambda _workspace: True)
    frames: list[str] = []

    class Lock:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def acquire(self) -> None:
            return None

        def try_acquire(self) -> bool:
            return True

        def release(self) -> None:
            frames.append("released")

    monkeypatch.setattr(jobs_worker, "ForgeWorkerLock", Lock)
    monkeypatch.setattr(jobs_worker, "run_worker_once", lambda **_kwargs: _false())

    async def _run() -> bool:
        return False

    async def _false() -> bool:
        return await _run()

    await jobs_worker.run_worker(
        once=True,
        poll_seconds=0.05,
        readiness=lambda state: frames.append(f"external:{state}"),
        on_active=lambda: frames.append("internal:activation+embedding"),
    )
    assert frames == [
        "internal:activation+embedding",
        "external:active",
        "released",
    ]
