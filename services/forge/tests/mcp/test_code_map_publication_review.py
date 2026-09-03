"""Production-path regressions for Forge claim and Code Map publication races."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, ClaimedJob
from contextunity.forge.jobs.errors import ForgeJobConflictError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.refresh_job import reconcile_terminal_code_map_artifacts
from contextunity.forge.workspace.identity import LocalWorkspace


def _enqueue(repository: ForgeJobRepository, *, workspace_id: str, revision: str) -> str:
    return repository.enqueue(
        workspace_id=workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="code-map",
        revision=revision,
        payload={},
    )["job_id"]


def _synchronize_sqlite_writer_admission(
    monkeypatch: pytest.MonkeyPatch,
    admission_requested: threading.Event,
) -> None:
    """Signal the exact worker request for SQLite writer admission."""
    from contextunity.forge.jobs import repository_storage

    open_connection = sqlite3.connect

    def trace_statement(statement: str) -> None:
        if statement == "BEGIN IMMEDIATE":
            admission_requested.set()

    def connect_with_admission_trace(
        database: str | Path,
        timeout: float = 5.0,
    ) -> sqlite3.Connection:
        connection = open_connection(database, timeout=timeout)
        connection.set_trace_callback(trace_statement)
        return connection

    monkeypatch.setattr(repository_storage.sqlite3, "connect", connect_with_admission_trace)


def test_claim_samples_lease_time_after_real_sqlite_writer_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A writer-admitted claim recovers the expiry persisted while it was blocked."""
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = _enqueue(repository, workspace_id="workspace-1", revision="revision-1")
    stale = repository.claim(workspace_id="workspace-1", owner="stale")
    assert stale is not None

    locked = sqlite3.connect(database, timeout=10.0)
    locked.execute("BEGIN IMMEDIATE")
    admission_requested = threading.Event()
    result: list[ClaimedJob | None] = []
    errors: list[BaseException] = []

    def claim_after_lock() -> None:
        try:
            result.append(repository.claim(workspace_id="workspace-1", owner="replacement"))
        except BaseException as error:
            errors.append(error)

    _synchronize_sqlite_writer_admission(monkeypatch, admission_requested)
    from contextunity.forge.jobs import repository_claims

    time_before_admission = 10.0
    persisted_expiry = 50.0
    time_after_admission = 100.0

    def time_at_writer_admission() -> float:
        return time_after_admission if admission_requested.is_set() else time_before_admission

    monkeypatch.setattr(repository_claims.time, "time", time_at_writer_admission)
    thread = threading.Thread(target=claim_after_lock)
    try:
        thread.start()
        assert admission_requested.wait(timeout=1.0)
        locked.execute(
            "UPDATE forge_jobs SET lease_expires_at=? WHERE job_id=?",
            (persisted_expiry, job_id),
        )
    finally:
        try:
            locked.commit()
        finally:
            try:
                locked.close()
            finally:
                thread.join(timeout=1.0)
                assert not thread.is_alive()

    assert errors == []
    replacement = result[0]
    assert replacement is not None
    assert replacement["job_id"] == job_id
    assert replacement["lease_epoch"] == stale["lease_epoch"] + 1


def test_fenced_effect_samples_lease_time_after_real_sqlite_writer_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A persisted expiry cannot alter durable state after writer admission."""
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    predecessor_id = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="predecessor",
        revision="revision-predecessor",
        payload={},
    )["job_id"]
    predecessor_claim = repository.claim(workspace_id="workspace-1", owner="predecessor")
    assert predecessor_claim is not None
    repository.complete(predecessor_claim, result_code="rebuilt")
    predecessor = repository.status(workspace_id="workspace-1", job_id=predecessor_id)
    assert predecessor is not None
    job_id = _enqueue(repository, workspace_id="workspace-1", revision="revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="fence-observer",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker")
    assert claim is not None and claim["job_id"] == job_id
    job = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert job is not None
    events = repository.read_events(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
    )

    def claim_state(
        connection: sqlite3.Connection,
    ) -> tuple[str, int, int, str | None, float | None]:
        row = connection.execute(
            "SELECT state,attempt,lease_epoch,lease_owner,lease_expires_at "
            "FROM forge_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        assert row is not None
        return (
            str(row[0]),
            int(row[1]),
            int(row[2]),
            str(row[3]) if row[3] is not None else None,
            float(row[4]) if row[4] is not None else None,
        )

    locked = sqlite3.connect(database, timeout=10.0)
    locked.execute("BEGIN IMMEDIATE")
    admission_requested = threading.Event()
    completed = threading.Event()
    invoked = threading.Event()
    errors: list[BaseException] = []

    def complete_after_lock() -> None:
        try:
            repository.complete_with_fenced_effect(
                claim,
                result_code="rebuilt",
                effect=invoked.set,
                rollback=lambda: None,
            )
        except BaseException as error:
            errors.append(error)
        finally:
            completed.set()

    _synchronize_sqlite_writer_admission(monkeypatch, admission_requested)
    from contextunity.forge.jobs import repository_fencing

    time_before_admission = 10.0
    persisted_expiry = 50.0
    time_after_admission = 100.0

    def time_at_writer_admission() -> float:
        return time_after_admission if admission_requested.is_set() else time_before_admission

    monkeypatch.setattr(repository_fencing.time, "time", time_at_writer_admission)
    thread = threading.Thread(target=complete_after_lock)
    try:
        thread.start()
        assert admission_requested.wait(timeout=1.0)
        locked.execute(
            "UPDATE forge_jobs SET lease_expires_at=? WHERE job_id=?",
            (persisted_expiry, job_id),
        )
        before_claim = claim_state(locked)
    finally:
        try:
            locked.commit()
        finally:
            try:
                locked.close()
            finally:
                thread.join(timeout=1.0)
                assert not thread.is_alive()
    assert completed.wait(timeout=1.0)

    assert len(errors) == 1 and isinstance(errors[0], ForgeJobConflictError)
    assert invoked.is_set() is False
    reopened = ForgeJobRepository(database)
    assert reopened.status(workspace_id="workspace-1", job_id=predecessor_id) == predecessor
    assert reopened.status(workspace_id="workspace-1", job_id=job_id) == job
    assert (
        reopened.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )
        == events
    )
    with sqlite3.connect(database) as connection:
        assert claim_state(connection) == before_claim
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)


def test_terminal_reconciliation_removes_final_attempt_staged_artifact(tmp_path: Path) -> None:
    """A terminal refresh cannot retain an unlinked staged database after a crash."""
    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    workspace = LocalWorkspace(root, root, cache, "workspace-terminal-staged")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    job_id = _enqueue(repository, workspace_id=workspace.workspace_id, revision="revision-1")
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker")
    assert claim is not None and claim["job_id"] == job_id
    repository.fail(claim, error_code="build_failed", retryable=False)
    staged = cache / f".code-map.{job_id}.final.sqlite"
    staged.write_bytes(b"staged")

    reconcile_terminal_code_map_artifacts(workspace, repository)

    assert not staged.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True], ids=["publish", "recover"])
async def test_cancelled_refresh_executor_cannot_publish_or_recover_after_handler_exits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    retry: bool,
) -> None:
    """Cancellation during build fences every later executor publication transition."""
    from contextunity.forge.jobs import runner
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    source = root / "services" / "demo" / "worker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None: pass\n", encoding="utf-8")
    workspace = LocalWorkspace(root, root, cache, "workspace-cancelled")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    job_id = _enqueue(repository, workspace_id=workspace.workspace_id, revision="revision-1")
    target = cache / "code-map.sqlite"
    if retry:
        index_builder.build(root, target, force=True)
    else:
        target.write_bytes(b"prior-index")
    prior_index = target.read_bytes()
    if retry:
        previous = repository.claim(workspace_id=workspace.workspace_id, owner="previous-worker")
        assert previous is not None
        repository.fail(previous, error_code="retry", retryable=True)
    started = threading.Event()
    release = threading.Event()
    build_completed = threading.Event()
    real_build = refresh_job.index_builder.build

    def blocked_build(
        root: Path,
        database: Path,
        *,
        force: bool,
        reuse_database: Path | None = None,
    ) -> dict[str, object]:
        started.set()
        try:
            assert release.wait(timeout=2.0)
            return dict(
                real_build(
                    root,
                    database,
                    force=force,
                    reuse_database=reuse_database,
                )
            )
        finally:
            build_completed.set()

    def lose_lease(*_args: object, **_kwargs: object) -> None:
        raise ForgeJobConflictError("lost")

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)

    def requested_revision(_root: Path) -> str:
        return "revision-1"

    monkeypatch.setattr(refresh_job, "desired_code_map_revision", requested_revision)
    monkeypatch.setattr(refresh_job.index_builder, "build", blocked_build)
    monkeypatch.setattr(repository, "renew", lose_lease)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)

    try:
        assert await runner.run_forge_job_once(
            repository, workspace.workspace_id, registry, owner="worker-cancelled"
        )
    finally:
        release.set()
        assert await asyncio.wait_for(asyncio.to_thread(build_completed.wait), timeout=1.0)

    for _ in range(100):
        if not list(cache.glob(".code-map.*.sqlite")):
            break
        await asyncio.sleep(0.01)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    assert target.read_bytes() == prior_index
    assert status is not None
    assert status["state"] == "running"
    assert status["result_code"] is None
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_repeated_cancellation_waits_for_publication_fence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Repeated cancellation cannot interrupt fencing behind the publication lock."""
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    workspace = LocalWorkspace(root, root, cache, "workspace-repeated-cancel")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    _enqueue(repository, workspace_id=workspace.workspace_id, revision="revision-1")
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-cancelled")
    assert claim is not None
    entered_publication = threading.Event()
    release_publication = threading.Event()
    real_complete = repository.complete_with_fenced_effect

    def blocked_complete(
        claim: ClaimedJob,
        *,
        result_code: str,
        effect: Callable[[], None],
        rollback: Callable[[], None],
    ) -> None:
        entered_publication.set()
        assert release_publication.wait(timeout=5)
        real_complete(
            claim,
            result_code=result_code,
            effect=effect,
            rollback=rollback,
        )

    def staged_build(
        _root: Path,
        temporary: Path,
        _target: Path,
        *,
        claim_guard: Callable[[], None],
        publish: Callable[[str], None],
    ) -> str:
        temporary.write_bytes(b"new-index")
        claim_guard()
        publish("rebuilt")
        return "rebuilt"

    def requested_revision(_root: Path) -> str:
        return "revision-1"

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(refresh_job, "desired_code_map_revision", requested_revision)
    monkeypatch.setattr(
        refresh_job.code_map_publication, "build_validate_and_publish_code_map", staged_build
    )
    monkeypatch.setattr(repository, "complete_with_fenced_effect", blocked_complete)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    task = asyncio.ensure_future(handler(claim))
    try:
        assert await asyncio.wait_for(asyncio.to_thread(entered_publication.wait), timeout=1.0)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
    finally:
        release_publication.set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1.0)
        assert task.done()

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None
    assert status["state"] == "running"
    assert status["result_code"] is None
    assert not (cache / "code-map.sqlite").exists()
    for _ in range(100):
        if not list(cache.glob(".code-map.*.sqlite")):
            break
        await asyncio.sleep(0.01)
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("has_prior_target", [False, True], ids=["initial", "prior"])
async def test_cancellation_after_physical_replace_rolls_back_before_receipt_fence_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    has_prior_target: bool,
) -> None:
    """Cancellation after replacement cannot retain an unreceipted Code Map generation."""
    from contextunity.forge.jobs import runner
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    source = root / "services" / "demo" / "worker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None: pass\n", encoding="utf-8")
    workspace = LocalWorkspace(root, root, cache, "workspace-replace-cancel")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    job_id = _enqueue(repository, workspace_id=workspace.workspace_id, revision="revision-1")
    target = cache / "code-map.sqlite"
    prior = b"prior-index"
    if has_prior_target:
        target.write_bytes(prior)
    replaced = threading.Event()
    cancelled = threading.Event()
    original_replace = Path.replace

    def cancel_after_physical_replace(path: Path, destination: Path) -> Path:
        result = original_replace(path, destination)
        if path.name.startswith(".code-map.") and destination.name == "code-map.sqlite":
            replaced.set()
            cancelled.set()
        return result

    def requested_revision(_root: Path) -> str:
        return "revision-1"

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(refresh_job, "desired_code_map_revision", requested_revision)
    monkeypatch.setattr(Path, "replace", cancel_after_physical_replace)
    registry = ForgeJobRegistry()
    monkeypatch.setattr(
        refresh_job,
        "threading",
        SimpleNamespace(Event=lambda: cancelled, Lock=threading.Lock),
    )
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)

    assert await runner.run_forge_job_once(
        repository, workspace.workspace_id, registry, owner="replace-cancel"
    )
    assert replaced.is_set()
    status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    assert status["state"] != "succeeded"
    assert status["result_code"] is None
    assert (target.read_bytes() == prior) if has_prior_target else not target.exists()
    for _ in range(100):
        if not list(cache.glob(".code-map.*.sqlite")):
            break
        await asyncio.sleep(0.01)
