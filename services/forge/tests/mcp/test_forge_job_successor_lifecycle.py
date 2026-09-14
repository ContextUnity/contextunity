"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

import multiprocessing
import os
import signal
import time
from multiprocessing.process import BaseProcess
from multiprocessing.synchronize import Barrier
from pathlib import Path
from typing import Literal, Protocol

import pytest
from support.forge_job_setup import assert_process_exit, enqueue, sqlite_connection

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DOCS_REFRESH_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import (
    ForgeJobConflictError,
    ForgeJobStorageError,
)
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository


def _enqueue_revision_process(database: str, revision: str) -> None:
    repository = ForgeJobRepository(Path(database))
    enqueue(repository, revision)


class _Settable(Protocol):
    def set(self) -> None: ...


def _ignore_terminate_process(started: _Settable) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    started.set()
    while True:
        signal.pause()


def _replace_then_crash_process(database: str, claim: ClaimedJob) -> None:
    repository = ForgeJobRepository(Path(database))
    repository.replace_with_successor(claim, revision="revision-2", payload={})
    os.kill(os.getpid(), signal.SIGKILL)


def _concurrently_replace_successor_process(
    database: str,
    claim: ClaimedJob,
    revision: str,
    barrier: Barrier,
) -> None:
    barrier.wait()
    repository = ForgeJobRepository(Path(database))
    try:
        repository.replace_with_successor(claim, revision=revision, payload={})
    except ForgeJobConflictError:
        return


def test_process_exit_cleanup_does_not_extend_declared_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    join_timeouts: list[float | None] = []
    original_join = BaseProcess.join

    def record_join(joined_process: BaseProcess, timeout: float | None = None) -> None:
        join_timeouts.append(timeout)
        original_join(joined_process, timeout)

    monkeypatch.setattr(BaseProcess, "join", record_join)
    context = multiprocessing.get_context("fork")
    started = context.Event()
    process = context.Process(target=_ignore_terminate_process, args=(started,))
    process.start()
    helper_owns_cleanup = False
    try:
        assert started.wait(timeout=1)
        process_id = process.pid
        assert process_id is not None

        began = time.monotonic()
        helper_owns_cleanup = True
        with pytest.raises(pytest.fail.Exception, match="job process did not exit"):
            assert_process_exit(process, timeout=0.1)

        assert time.monotonic() - began < 0.2
        assert all(
            join_timeout is not None and 0 <= join_timeout <= 0.1 for join_timeout in join_timeouts
        )
        with pytest.raises(ProcessLookupError):
            os.kill(process_id, 0)
    finally:
        if not helper_owns_cleanup:
            if process.is_alive():
                process.kill()
            process.join(timeout=1)
            if process.is_alive():
                pytest.fail("SIGTERM-resistant test process survived cleanup")
            process.close()


def test_running_job_has_at_most_one_queued_successor(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == first

    second = enqueue(repository, "revision-2")
    third = enqueue(repository, "revision-3")

    assert repository.status(workspace_id="workspace-1", job_id=first)["state"] == "running"
    assert repository.status(workspace_id="workspace-1", job_id=second)["state"] == "superseded"
    assert repository.status(workspace_id="workspace-1", job_id=third)["state"] == "queued"


def test_twenty_revision_cross_process_burst_keeps_one_running_and_one_successor(
    tmp_path: Path,
) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    running_id = enqueue(repository, "revision-0")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == running_id

    context = multiprocessing.get_context("fork")
    processes = [
        context.Process(
            target=_enqueue_revision_process,
            args=(str(database), f"revision-{revision}"),
        )
        for revision in range(1, 21)
    ]
    for process in processes:
        process.start()
    for process in processes:
        assert_process_exit(process, timeout=15)

    with sqlite_connection(database) as connection:
        states = dict(connection.execute("SELECT state,count(*) FROM forge_jobs GROUP BY state"))
        successor = connection.execute(
            "SELECT revision FROM forge_jobs WHERE state='queued'"
        ).fetchone()
    assert states == {"queued": 1, "running": 1, "superseded": 19}
    assert successor is not None


def test_replace_with_successor_is_atomic_and_fenced(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    successor = repository.replace_with_successor(
        claim,
        revision="revision-2",
        payload={},
    )
    predecessor = repository.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "superseded"
    assert predecessor["result_code"] == "newer_revision"
    assert predecessor["successor_job_id"] == successor["job_id"]
    assert predecessor["successor_state"] == "queued"
    assert (
        repository.status(workspace_id="workspace-1", job_id=successor["job_id"])["state"]
        == "queued"
    )
    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(claim, revision="revision-3", payload={})


def test_replace_with_successor_replays_equal_revision_after_reopen(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    first = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    successor = repository.replace_with_successor(claim, revision="revision-2", payload={})
    reopened = ForgeJobRepository(database)
    replayed = reopened.replace_with_successor(claim, revision="revision-2", payload={})

    assert replayed == {**successor, "deduplicated": True}
    reopened_predecessor = reopened.status(workspace_id="workspace-1", job_id=first)
    assert reopened_predecessor["successor_job_id"] == successor["job_id"]
    with sqlite_connection(database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 2


def test_successor_link_survives_worker_crash_after_atomic_replacement(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    first = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    worker = multiprocessing.get_context("fork").Process(
        target=_replace_then_crash_process,
        args=(str(database), claim),
    )
    worker.start()
    assert_process_exit(worker, expected_exitcode=-signal.SIGKILL)

    reopened = ForgeJobRepository(database)
    predecessor = reopened.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "superseded"
    assert predecessor["successor_job_id"] is not None
    assert (
        reopened.status(workspace_id="workspace-1", job_id=predecessor["successor_job_id"])["state"]
        == "queued"
    )


def test_expired_claim_cannot_create_or_link_successor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_admission

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=1.0)
    assert claim is not None
    now[0] = 101.0

    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(claim, revision="revision-2", payload={})

    predecessor = repository.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "running"
    assert predecessor["successor_job_id"] is None


@pytest.mark.parametrize(
    "recovered_fence",
    ("owner", "epoch"),
    ids=("owner-only", "epoch-only"),
)
def test_recovered_claim_with_one_current_fence_cannot_replace_successor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recovered_fence: Literal["owner", "epoch"],
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = enqueue(repository, "revision-1")
    expired_claim = repository.claim(
        workspace_id="workspace-1",
        owner="expired-owner",
        lease_seconds=1.0,
    )
    assert expired_claim is not None

    now[0] = 101.0
    recovered_claim = repository.claim(workspace_id="workspace-1", owner="recovery-owner")
    assert recovered_claim is not None
    assert recovered_claim["job_id"] == job_id
    assert recovered_claim["lease_owner"] == "recovery-owner"
    assert recovered_claim["lease_epoch"] == expired_claim["lease_epoch"] + 1

    stale_claim = expired_claim.copy()
    if recovered_fence == "owner":
        stale_claim["lease_owner"] = recovered_claim["lease_owner"]
        assert stale_claim["lease_epoch"] == expired_claim["lease_epoch"]
    else:
        stale_claim["lease_epoch"] = recovered_claim["lease_epoch"]
        assert stale_claim["lease_owner"] == expired_claim["lease_owner"]
    database_before = database.read_bytes()

    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(stale_claim, revision="revision-2", payload={})

    recovered = ForgeJobRepository(database).status(workspace_id="workspace-1", job_id=job_id)
    assert recovered["state"] == "running"
    assert recovered["successor_job_id"] is None
    assert database.read_bytes() == database_before


def test_concurrent_different_revisions_create_one_linked_successor_without_orphan(
    tmp_path: Path,
) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    predecessor_id = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    context = multiprocessing.get_context("fork")
    barrier = context.Barrier(2)
    processes = [
        context.Process(
            target=_concurrently_replace_successor_process,
            args=(str(database), claim, revision, barrier),
        )
        for revision in ("revision-2", "revision-3")
    ]
    for process in processes:
        process.start()
    for process in processes:
        assert_process_exit(process, timeout=15)

    with sqlite_connection(database) as connection:
        successor_rows = connection.execute(
            "SELECT job_id,revision FROM forge_jobs WHERE job_id<>?", (predecessor_id,)
        ).fetchall()
        linked_successors = connection.execute(
            "SELECT successor_job_id FROM forge_jobs WHERE successor_job_id IS NOT NULL"
        ).fetchall()
        unlinked_queued_count = connection.execute(
            "SELECT count(*) FROM forge_jobs WHERE state='queued' "
            "AND job_id NOT IN (SELECT successor_job_id FROM forge_jobs "
            "WHERE successor_job_id IS NOT NULL)"
        ).fetchone()

    assert len(successor_rows) == 1
    successor_id, successor_revision = successor_rows[0]
    assert successor_revision in {"revision-2", "revision-3"}
    assert linked_successors == [(successor_id,)]
    assert unlinked_queued_count == (0,)


def test_recovery_continuation_reuses_queued_successor_and_makes_it_claimable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    predecessor_id = enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    queued_successor = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="revision-2",
        payload={},
        policy=EnqueuePolicy(quiet_delay_seconds=30.0, max_delay_seconds=30.0),
    )
    assert repository.claim(workspace_id="workspace-1", owner="early-recovery") is None

    replacement = repository.replace_with_successor(
        claim,
        revision="revision-2",
        payload={},
        policy=EnqueuePolicy.for_recovery_continuation(),
    )
    assert replacement["job_id"] == queued_successor["job_id"]
    assert replacement["deduplicated"] is True

    reopened = ForgeJobRepository(database)
    predecessor = reopened.status(workspace_id="workspace-1", job_id=predecessor_id)
    assert predecessor["state"] == "superseded"
    assert predecessor["successor_job_id"] == queued_successor["job_id"]
    continuation_claim = reopened.claim_job(
        job_id=queued_successor["job_id"],
        workspace_id="workspace-1",
        owner="recovery-owner",
    )
    assert continuation_claim is not None
    assert continuation_claim["job_id"] == queued_successor["job_id"]


def test_same_documentation_plan_does_not_mutate_or_admit_successor(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:refresh",
        revision="request-revision",
        payload={"service": None, "force": False, "paths": None, "deleted_source_paths": []},
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.bind_plan(claim, plan_digest="a" * 64, items_total=1)

    result = repository.replace_with_successor(
        claim,
        revision="a" * 64,
        payload=claim["payload"],
        candidate_plan_digest="a" * 64,
    )

    assert result["outcome"] == "same_plan"
    status = repository.status(workspace_id="workspace-1", job_id=first["job_id"])
    assert status["state"] == "running"
    assert status["successor_job_id"] is None
    with sqlite_connection(repository.database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 1


def test_read_only_noncanonical_schema_rejects_without_losing_jobs(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = enqueue(repository, "revision-1")
    with sqlite_connection(database) as connection:
        connection.execute("DROP INDEX forge_jobs_claim")
        connection.execute("ALTER TABLE forge_jobs DROP COLUMN successor_job_id")
        connection.execute(
            "CREATE INDEX forge_jobs_claim ON forge_jobs(workspace_id,state,ready_at,admission_seq)"
        )
        connection.execute("PRAGMA user_version=6")

    before = database.read_bytes()
    with pytest.raises(ForgeJobStorageError, match="Unsupported"):
        ForgeJobRepository(database, create=False)
    assert database.read_bytes() == before
    with sqlite_connection(database) as connection:
        assert connection.execute(
            "SELECT revision FROM forge_jobs WHERE job_id=?", (job_id,)
        ).fetchone() == ("revision-1",)


def test_successor_replacement_prunes_terminal_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage

    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 1)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-0")
    for index in range(1, 6):
        claim = repository.claim(workspace_id="workspace-1", owner=f"worker-{index}")
        assert claim is not None
        repository.replace_with_successor(
            claim,
            revision=f"revision-{index}",
            payload={},
        )

    with sqlite_connection(repository.database) as connection:
        terminal_count = connection.execute(
            "SELECT count(*) FROM forge_jobs WHERE state IN ('succeeded','failed','superseded')"
        ).fetchone()[0]
        event_count = connection.execute("SELECT count(*) FROM forge_job_events").fetchone()[0]
    assert terminal_count <= 1
    assert event_count <= 4
