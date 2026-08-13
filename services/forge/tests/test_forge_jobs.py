# pyright: reportPrivateUsage=false
"""Durability, fencing, deduplication, and subscription tests for Forge jobs."""

from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
import sqlite3
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import pytest

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    DOCS_REFRESH_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import (
    ForgeJobConflictError,
    ForgeJobInvalidArgumentError,
    ForgeJobStorageError,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository


def _enqueue_revision_process(database: str, revision: str) -> None:
    repository = ForgeJobRepository(Path(database))
    _enqueue(repository, revision)


class _Waitable(Protocol):
    def wait(self, timeout: float | None = None) -> bool: ...


def _open_repository_process(database: str, start: _Waitable) -> None:
    start.wait(10)
    ForgeJobRepository(Path(database))


def _replace_then_crash_process(database: str, claim: ClaimedJob) -> None:
    repository = ForgeJobRepository(Path(database))
    repository.replace_with_successor(claim, revision="revision-2", payload={})
    os._exit(0)


def _enqueue(repository: ForgeJobRepository, revision: str) -> str:
    return repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision=revision,
        payload={},
    )["job_id"]


def test_document_lifecycle_receipt_is_fenced_append_only_and_replay_exact(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    receipt = {
        "operation_id": str(uuid4()),
        "document_key": "forge:workspace-1:docs/proof.md",
        "input_revision": "a" * 64,
        "expected_revision_id": None,
        "source_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "previous_revision_id": None,
        "operation": "create",
        "outcome": "created",
        "state": "active",
    }

    recorded = repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    replayed = repository.record_document_lifecycle_receipt(claim, receipt=receipt)

    assert replayed == recorded
    assert recorded["receipt_sequence"] == 1
    assert (
        repository.latest_document_lifecycle_receipt(
            workspace_id="workspace-1",
            document_key="forge:workspace-1:docs/proof.md",
        )
        == recorded
    )
    with pytest.raises(ForgeJobConflictError):
        repository.record_document_lifecycle_receipt(
            claim,
            receipt={**receipt, "input_revision": "b" * 64},
        )


def test_repository_preserves_global_admission_order_when_wall_clock_moves_backward(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:first-request",
        revision="revision-1",
        payload={},
    )
    now[0] = 99.0
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:second-request",
        revision="revision-2",
        payload={},
    )

    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")

    assert claim is not None
    assert claim["job_id"] == first["job_id"]
    assert claim["job_id"] != second["job_id"]
    assert first["sequence"] == second["sequence"] == 1


def test_repository_closes_every_connection_after_public_operations(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = _enqueue(repository, "revision-1")

    with repository._connect() as connection:
        assert connection.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")

    for _ in range(100):
        assert repository.status(workspace_id="workspace-1", job_id=job_id) is not None

    if Path("/proc/self/fd").is_dir():
        open_database_fds = []
        for descriptor in Path("/proc/self/fd").iterdir():
            try:
                if descriptor.resolve() == database.resolve():
                    open_database_fds.append(descriptor)
            except OSError:
                continue
        assert open_database_fds == []


def test_repository_rejects_incomplete_owned_schema(tmp_path: Path) -> None:
    incomplete = tmp_path / "incomplete.sqlite3"
    with sqlite3.connect(incomplete) as connection:
        connection.execute(
            "CREATE TABLE forge_jobs("
            "job_id TEXT PRIMARY KEY,workspace_id TEXT,kind TEXT,resource_key TEXT,"
            "revision TEXT,sequence INTEGER,state TEXT,lease_epoch INTEGER,created_at REAL)"
        )
    incomplete.chmod(0o600)

    with pytest.raises(ForgeJobStorageError, match="Incomplete|schema"):
        ForgeJobRepository(incomplete)


def test_repository_rejects_weakened_admission_index(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    with sqlite3.connect(database) as connection:
        connection.execute("DROP INDEX forge_jobs_admission")
        connection.execute(
            "CREATE INDEX forge_jobs_admission ON forge_jobs(workspace_id,admission_seq)"
        )

    with pytest.raises(ForgeJobStorageError, match="schema|indexes"):
        ForgeJobRepository(database)


def test_repository_rejects_prior_schema_without_mutating_bytes(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE legacy_jobs(job_id TEXT PRIMARY KEY)")
        connection.execute("PRAGMA user_version=7")
    database.chmod(0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="Unsupported|schema"):
        ForgeJobRepository(database)

    assert database.read_bytes() == before


def test_repository_fresh_creation_has_canonical_v1_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)

    with sqlite3.connect(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(forge_jobs)")}
        claim_index = tuple(
            row[2] for row in connection.execute("PRAGMA index_info(forge_jobs_claim)")
        )

    assert version == 1
    assert {"ready_at", "first_requested_at", "last_requested_at"} <= columns
    assert claim_index == ("workspace_id", "state", "ready_at", "admission_seq")


def test_concurrent_first_open_converges_on_canonical_v1(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    context = multiprocessing.get_context("spawn")
    start = context.Event()
    processes = [
        context.Process(target=_open_repository_process, args=(str(database), start))
        for _ in range(8)
    ]
    for process in processes:
        process.start()
    start.set()
    for process in processes:
        process.join(15)
        assert process.exitcode == 0

    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1


def test_repository_delete_and_reopen_recreates_canonical_v1(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    _enqueue(repository, "revision-1")
    database.unlink()

    ForgeJobRepository(database)

    with sqlite3.connect(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        count = connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0]
    assert version == 1
    assert count == 0


@pytest.mark.parametrize("object_kind", ["view", "trigger"])
def test_repository_rejects_nonpristine_object_only_database_unchanged(
    tmp_path: Path,
    object_kind: str,
) -> None:
    database = tmp_path / f"{object_kind}.sqlite3"
    with sqlite3.connect(database) as connection:
        if object_kind == "view":
            connection.execute("CREATE VIEW unexpected AS SELECT 1 AS value")
        else:
            connection.execute("PRAGMA writable_schema=ON")
            connection.execute(
                "INSERT INTO sqlite_master(type,name,tbl_name,rootpage,sql) "
                "VALUES ('trigger','unexpected','missing',0,"
                "'CREATE TRIGGER unexpected AFTER INSERT ON missing BEGIN SELECT 1; END')"
            )
            connection.execute("PRAGMA writable_schema=OFF")
    database.chmod(0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="schema|unavailable|invalid"):
        ForgeJobRepository(database)

    assert database.read_bytes() == before


def test_repository_rejects_weakened_receipt_constraint_and_trigger(tmp_path: Path) -> None:
    weakened = tmp_path / "weakened.sqlite3"
    ForgeJobRepository(weakened)
    with sqlite3.connect(weakened) as connection:
        connection.execute("PRAGMA writable_schema=ON")
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='forge_document_lifecycle_receipts'"
        ).fetchone()
        assert row is not None
        connection.execute(
            "UPDATE sqlite_master SET sql=? WHERE type='table' "
            "AND name='forge_document_lifecycle_receipts'",
            (str(row[0]).replace("CHECK(state IN ('active','deleted'))", "CHECK(1)"),),
        )
        connection.execute("PRAGMA writable_schema=OFF")
    with pytest.raises(ForgeJobStorageError, match="schema"):
        ForgeJobRepository(weakened)

    triggered = tmp_path / "triggered.sqlite3"
    ForgeJobRepository(triggered)
    with sqlite3.connect(triggered) as connection:
        connection.execute(
            "CREATE TRIGGER unexpected AFTER INSERT ON forge_document_lifecycle_receipts "
            "BEGIN SELECT 1; END"
        )
    with pytest.raises(ForgeJobStorageError, match="schema|triggers"):
        ForgeJobRepository(triggered)


def test_repository_rejects_corrupt_foreign_and_future_schema(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not sqlite")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(corrupt)

    foreign = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign) as connection:
        connection.execute("CREATE TABLE unrelated(value TEXT)")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(foreign)

    future = tmp_path / "future.sqlite3"
    with sqlite3.connect(future) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(future)


def test_repository_rejects_symlinked_database(tmp_path: Path) -> None:
    target = tmp_path / "target.sqlite3"
    target.touch()
    link = tmp_path / "jobs.sqlite3"
    link.symlink_to(target)
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(link)


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm"])
def test_repository_rejects_insecure_storage_mode_before_use(tmp_path: Path, suffix: str) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    target = database.with_name(f"{database.name}{suffix}")
    if not target.exists():
        target.write_bytes(b"sidecar")
    target.chmod(0o644)
    before = target.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="permissions"):
        ForgeJobRepository(database)

    assert target.read_bytes() == before
    assert target.stat().st_mode & 0o777 == 0o644


def test_registry_is_closed_and_rejects_duplicate_handlers() -> None:
    registry = ForgeJobRegistry()

    async def handler(_claim: ClaimedJob) -> None:
        return None

    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register("caller.selected.kind", handler)
    registry.register(CODE_MAP_REFRESH_KIND, handler)
    with pytest.raises(ForgeJobInvalidArgumentError):
        registry.register(CODE_MAP_REFRESH_KIND, handler)


def test_enqueue_deduplicates_exact_revision_and_supersedes_queued_successor(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")

    first = _enqueue(repository, "revision-1")
    duplicate = _enqueue(repository, "revision-1")
    second = _enqueue(repository, "revision-2")

    assert duplicate == first
    assert repository.status(workspace_id="workspace-1", job_id=first)["state"] == "superseded"
    assert repository.status(workspace_id="workspace-1", job_id=second)["state"] == "queued"


def test_ordered_documentation_revisions_do_not_supersede_each_other(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:request",
        revision="revision-1",
        payload={},
    )
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:request",
        revision="revision-2",
        payload={},
    )

    assert (
        repository.status(workspace_id="workspace-1", job_id=first["job_id"])["state"] == "queued"
    )
    assert (
        repository.status(workspace_id="workspace-1", job_id=second["job_id"])["state"] == "queued"
    )


def test_running_job_has_at_most_one_queued_successor(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == first

    second = _enqueue(repository, "revision-2")
    third = _enqueue(repository, "revision-3")

    assert repository.status(workspace_id="workspace-1", job_id=first)["state"] == "running"
    assert repository.status(workspace_id="workspace-1", job_id=second)["state"] == "superseded"
    assert repository.status(workspace_id="workspace-1", job_id=third)["state"] == "queued"


def test_twenty_revision_cross_process_burst_keeps_one_running_and_one_successor(
    tmp_path: Path,
) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    running_id = _enqueue(repository, "revision-0")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == running_id

    context = multiprocessing.get_context("spawn")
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
        process.join(15)
        assert process.exitcode == 0

    with sqlite3.connect(database) as connection:
        states = dict(connection.execute("SELECT state,count(*) FROM forge_jobs GROUP BY state"))
        successor = connection.execute(
            "SELECT revision FROM forge_jobs WHERE state='queued'"
        ).fetchone()
    assert states == {"queued": 1, "running": 1, "superseded": 19}
    assert successor is not None


def test_exact_dedupe_extends_quiet_deadline_without_exceeding_max_delay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    policy = EnqueuePolicy(quiet_delay_seconds=5.0, max_delay_seconds=12.0)

    first = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    now[0] = 104.0
    second = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    assert second["job_id"] == first["job_id"]
    assert second["deduplicated"] is True
    assert repository.next_readiness_deadline(workspace_id="workspace-1") == 109.0
    now[0] = 108.0
    third = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision="exact-revision",
        payload={},
        policy=policy,
    )
    assert third["job_id"] == first["job_id"]
    assert repository.next_readiness_deadline(workspace_id="workspace-1") == 112.0
    assert repository.claim(workspace_id="workspace-1", owner="early") is None
    now[0] = 112.0
    claim = repository.claim(workspace_id="workspace-1", owner="ready")
    assert claim is not None and claim["job_id"] == first["job_id"]


def test_bypass_policy_is_immediately_ready_and_clock_jumps_fail_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_admission, repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_admission.time, "time", lambda: now[0])
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    delayed = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="delayed",
        revision="revision-1",
        payload={},
        policy=EnqueuePolicy(quiet_delay_seconds=5.0, max_delay_seconds=10.0),
    )
    now[0] = 90.0
    backward = repository.claim(workspace_id="workspace-1", owner="clock-jump")
    assert backward is not None and backward["job_id"] == delayed["job_id"]

    bypassed = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="forced",
        revision="revision-2",
        payload={"force": True},
        policy=EnqueuePolicy(
            quiet_delay_seconds=5.0,
            max_delay_seconds=10.0,
            bypass_debounce=True,
        ),
    )
    immediate = repository.claim(workspace_id="workspace-1", owner="forced")
    assert immediate is not None and immediate["job_id"] == bypassed["job_id"]


def test_expired_lease_is_recovered_and_old_epoch_is_fenced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    stale = repository.claim(
        workspace_id="workspace-1",
        owner="worker-1",
        lease_seconds=1.0,
    )
    assert stale is not None

    now[0] = 102.0
    with pytest.raises(ForgeJobConflictError):
        repository.complete(stale, result_code="rebuilt")
    with pytest.raises(ForgeJobConflictError):
        repository.renew(stale, lease_seconds=1.0)
    with pytest.raises(ForgeJobConflictError):
        repository.update_progress(
            stale,
            items_total=0,
            items_completed=0,
            items_failed=0,
        )
    replacement = repository.claim(
        workspace_id="workspace-1",
        owner="worker-2",
        lease_seconds=1.0,
    )
    assert replacement is not None
    assert replacement["lease_epoch"] == stale["lease_epoch"] + 1
    with pytest.raises(ForgeJobConflictError):
        repository.complete(stale, result_code="rebuilt")
    repository.complete(replacement, result_code="rebuilt")


def test_subscription_replays_redacted_ordered_events_and_acknowledges(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="session:test",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")

    events = repository.read_events(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
    )
    assert [event["state"] for event in events] == ["queued", "running", "succeeded"]
    assert all("resource_key" not in event for event in events)

    cursor = events[-1]["event_seq"]
    repository.acknowledge(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
        cursor=cursor,
    )
    assert (
        repository.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )
        == []
    )


def test_replace_with_successor_is_atomic_and_fenced(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    first = _enqueue(repository, "revision-1")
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
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None

    successor = repository.replace_with_successor(claim, revision="revision-2", payload={})
    reopened = ForgeJobRepository(database)
    replayed = reopened.replace_with_successor(claim, revision="revision-2", payload={})

    assert replayed == {**successor, "deduplicated": True}
    reopened_predecessor = reopened.status(workspace_id="workspace-1", job_id=first)
    assert reopened_predecessor["successor_job_id"] == successor["job_id"]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 2


def test_successor_link_survives_worker_crash_after_atomic_replacement(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    worker = multiprocessing.Process(
        target=_replace_then_crash_process,
        args=(str(database), claim),
    )
    worker.start()
    worker.join(timeout=10)
    assert worker.exitcode == 0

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
    first = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=1.0)
    assert claim is not None
    now[0] = 101.0

    with pytest.raises(ForgeJobConflictError):
        repository.replace_with_successor(claim, revision="revision-2", payload={})

    predecessor = repository.status(workspace_id="workspace-1", job_id=first)
    assert predecessor["state"] == "running"
    assert predecessor["successor_job_id"] is None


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
    with sqlite3.connect(repository.database) as connection:
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 1


def test_noncanonical_schema_rejects_without_losing_jobs(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = _enqueue(repository, "revision-1")
    with sqlite3.connect(database) as connection:
        connection.execute("DROP INDEX forge_jobs_claim")
        connection.execute("ALTER TABLE forge_jobs DROP COLUMN successor_job_id")
        connection.execute(
            "CREATE INDEX forge_jobs_claim ON forge_jobs(workspace_id,state,ready_at,admission_seq)"
        )
        connection.execute("PRAGMA user_version=6")

    before = database.read_bytes()
    with pytest.raises(ForgeJobStorageError, match="Unsupported"):
        ForgeJobRepository(database)
    assert database.read_bytes() == before
    with sqlite3.connect(database) as connection:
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
    _enqueue(repository, "revision-0")
    for index in range(1, 6):
        claim = repository.claim(workspace_id="workspace-1", owner=f"worker-{index}")
        assert claim is not None
        repository.replace_with_successor(
            claim,
            revision=f"revision-{index}",
            payload={},
        )

    with sqlite3.connect(repository.database) as connection:
        terminal_count = connection.execute(
            "SELECT count(*) FROM forge_jobs WHERE state IN ('succeeded','failed','superseded')"
        ).fetchone()[0]
        event_count = connection.execute("SELECT count(*) FROM forge_job_events").fetchone()[0]
    assert terminal_count <= 1
    assert event_count <= 4


def test_claim_quarantines_malformed_payload_and_continues(tmp_path: Path) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    poison = _enqueue(repository, "revision-1")
    valid = repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-2",
        revision="revision-2",
        payload={},
    )["job_id"]
    with sqlite3.connect(repository.database) as connection:
        connection.execute(
            "UPDATE forge_jobs SET payload_json='not-json' WHERE job_id=?",
            (poison,),
        )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None and claim["job_id"] == valid
    poison_status = repository.status(workspace_id="workspace-1", job_id=poison)
    assert poison_status["state"] == "failed"
    assert poison_status["error_code"] == "malformed_payload"


def test_runner_treats_invalid_job_contract_as_non_retryable(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def invalid(_claim: ClaimedJob) -> None:
        raise ForgeJobInvalidArgumentError("invalid progress")

    registry.register(CODE_MAP_REFRESH_KIND, invalid)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["attempt"] == 1
    assert status["error_code"] == "invalid_job_contract"


def test_progress_bound_covers_documentation_discovery_limit(tmp_path: Path) -> None:
    from contextunity.forge.jobs.repository import MAX_PROGRESS_ITEMS

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.bind_plan(claim, plan_digest="a" * 64, items_total=4_160)
    repository.update_progress(
        claim,
        items_total=4_160,
        items_completed=4_160,
        items_failed=0,
    )
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.update_progress(
            claim,
            items_total=MAX_PROGRESS_ITEMS + 1,
            items_completed=0,
            items_failed=0,
        )


def test_runner_converts_unexpected_handler_error_to_retry_state(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def fail(_claim: ClaimedJob) -> None:
        raise RuntimeError("secret detail")

    registry.register(CODE_MAP_REFRESH_KIND, fail)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "handler_failed"


@pytest.mark.asyncio
async def test_runner_cancels_handler_immediately_when_lease_renewal_is_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner
    from contextunity.forge.jobs.errors import ForgeJobConflictError

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    def lose_lease(_claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        raise ForgeJobConflictError("lost")

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(repository, "renew", lose_lease)

    assert await runner.run_forge_job_once(repository, "workspace-1", registry, owner="worker-1")
    assert started.is_set()
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_runner_cancels_handler_when_workspace_identity_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()
    active = [True]

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        active[0] = False
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)

    assert await runner.run_forge_job_once(
        repository,
        "workspace-1",
        registry,
        owner="worker-1",
        active_guard=lambda: active[0],
    )
    assert started.is_set()
    assert cancelled.is_set()
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_changed"


@pytest.mark.asyncio
async def test_runner_records_worker_contract_loss_after_claim(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    active = iter((True, False))

    assert await run_forge_job_once(
        repository,
        "workspace-1",
        ForgeJobRegistry(),
        owner="worker-1",
        active_guard=lambda: next(active),
        inactive_error_code="worker_contract_changed",
        inactive_retryable=True,
    )
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_contract_changed"


@pytest.mark.asyncio
async def test_worker_releases_versioned_lock_when_contract_is_inactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir()
    local_workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=cache,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: local_workspace)
    monkeypatch.setattr(worker, "open_job_repository", lambda _workspace: repository)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", lambda *_args: None)
    monkeypatch.setattr(worker, "register_documentation_jobs", lambda *_args: None)
    monkeypatch.setattr(
        repository,
        "recover_interrupted",
        lambda **_kwargs: pytest.fail("inactive worker must not recover jobs"),
    )
    contract = f"sha256:{'a' * 64}"

    await worker.run_worker(
        once=False,
        poll_seconds=0.1,
        active_guard=lambda: False,
        worker_contract=contract,
    )

    lock_path = cache / "forge-jobs-worker.lock"
    assert json.loads(lock_path.read_text()) == {
        "contract": contract,
        "pid": os.getpid(),
        "schema": 1,
    }
    with ForgeWorkerLock(lock_path, timeout_seconds=0.1, owner_contract=contract):
        pass


def test_renewed_lease_prevents_takeover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.forge.jobs import repository_claims

    now = [100.0]
    monkeypatch.setattr(repository_claims.time, "time", lambda: now[0])
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1", lease_seconds=2.0)
    assert claim is not None
    now[0] = 101.0
    repository.renew(claim, lease_seconds=2.0)
    now[0] = 102.5
    assert repository.claim(workspace_id="workspace-1", owner="worker-2") is None
    repository.complete(claim, result_code="rebuilt")


def test_lock_successor_recovers_interrupted_claim_without_waiting_for_lease(
    tmp_path: Path,
) -> None:
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="crashed-worker")
    assert claim is not None

    assert repository.recover_interrupted(workspace_id="workspace-1") == 1

    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_recovered"
    assert repository.claim(workspace_id="workspace-1", owner="replacement-worker") is not None


def test_terminal_retention_preserves_unexpired_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage

    monkeypatch.setattr(repository_storage, "MAX_TERMINAL_JOBS", 0)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="reader",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")
    assert repository.status(workspace_id="workspace-1", job_id=job_id)["state"] == "succeeded"
    assert repository.read_events(
        workspace_id="workspace-1",
        subscription_id=subscription["subscription_id"],
    )


def test_event_hard_cap_explicitly_expires_lagging_subscription(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage
    from contextunity.forge.jobs.errors import ForgeJobNotFoundError

    monkeypatch.setattr(repository_storage, "MAX_EVENTS", 2)
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = _enqueue(repository, "revision-1")
    subscription = repository.subscribe(
        workspace_id="workspace-1",
        job_id=job_id,
        consumer_key="lagging-reader",
    )
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.complete(claim, result_code="rebuilt")

    with pytest.raises(ForgeJobNotFoundError):
        repository.read_events(
            workspace_id="workspace-1",
            subscription_id=subscription["subscription_id"],
        )
