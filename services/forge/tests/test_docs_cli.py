"""Generic Forge documentation CLI and worker adapter tests."""

from __future__ import annotations

from pathlib import Path

import pytest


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
    cache.mkdir()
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
    cache.mkdir()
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

    assert sleeps == [0.25]
    assert lock_paths == [(cache / "forge-jobs-worker.lock", 5.0)]
