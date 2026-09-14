"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

import json
import multiprocessing
import os
import sqlite3
from pathlib import Path
from typing import Never, Protocol
from uuid import uuid4

import pytest
from support.forge_job_setup import assert_process_exit, enqueue, sqlite_connection

from contextunity.forge.jobs.errors import ForgeJobNotFoundError, ForgeJobStorageError
from contextunity.forge.jobs.repository import ForgeJobRepository


class _Waitable(Protocol):
    def wait(self, timeout: float | None = None) -> bool: ...


def _open_repository_process(database: str, start: _Waitable) -> None:
    start.wait(10)
    ForgeJobRepository(Path(database))


def test_repository_closes_every_connection_after_public_operations(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    job_id = enqueue(repository, "revision-1")

    for _ in range(100):
        assert repository.status(workspace_id="workspace-1", job_id=job_id) is not None

    if Path("/proc/self/fd").is_dir():
        open_database_fds: list[Path] = []
        for descriptor in Path("/proc/self/fd").iterdir():
            try:
                if descriptor.resolve() == database.resolve():
                    open_database_fds.append(descriptor)
            except OSError:
                continue
        assert open_database_fds == []


def test_repository_rejects_incomplete_owned_schema(tmp_path: Path) -> None:
    incomplete = tmp_path / "incomplete.sqlite3"
    with sqlite_connection(incomplete) as connection:
        connection.execute(
            "CREATE TABLE forge_jobs("
            "job_id TEXT PRIMARY KEY,workspace_id TEXT,kind TEXT,resource_key TEXT,"
            "revision TEXT,sequence INTEGER,state TEXT,lease_epoch INTEGER,created_at REAL)"
        )
    incomplete.chmod(0o600)

    with pytest.raises(ForgeJobStorageError, match="Incomplete|schema"):
        ForgeJobRepository(incomplete, create=False)


def test_repository_rejects_weakened_admission_index(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    with sqlite_connection(database) as connection:
        connection.execute("DROP INDEX forge_jobs_admission")
        connection.execute(
            "CREATE INDEX forge_jobs_admission ON forge_jobs(workspace_id,admission_seq)"
        )

    with pytest.raises(ForgeJobStorageError, match="schema|indexes"):
        ForgeJobRepository(database, create=False)


def test_repository_rejects_prior_schema_without_mutating_bytes(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    with sqlite_connection(database) as connection:
        connection.execute("CREATE TABLE legacy_jobs(job_id TEXT PRIMARY KEY)")
        connection.execute("PRAGMA user_version=7")
    database.chmod(0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="Unsupported|schema"):
        ForgeJobRepository(database, create=False)

    assert database.read_bytes() == before


def test_repository_fresh_creation_has_canonical_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)

    with sqlite_connection(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in connection.execute("PRAGMA table_info(forge_jobs)")}
        claim_index = tuple(
            row[2] for row in connection.execute("PRAGMA index_info(forge_jobs_claim)")
        )

    assert version == 1
    assert {"ready_at", "first_requested_at", "last_requested_at"} <= columns
    assert claim_index == ("workspace_id", "state", "ready_at", "admission_seq")


def test_read_only_repository_does_not_initialize_empty_cache(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    database.touch(mode=0o600)
    before = database.read_bytes()

    with pytest.raises(ForgeJobStorageError, match="schema is missing"):
        ForgeJobRepository(database, create=False)

    assert database.read_bytes() == before


@pytest.mark.parametrize("stale", [False, True])
def test_concurrent_first_open_converges_on_canonical_schema(tmp_path: Path, stale: bool) -> None:
    database = tmp_path / "jobs.sqlite3"
    if stale:
        with sqlite_connection(database) as connection:
            connection.execute("PRAGMA user_version=5")
        database.chmod(0o600)
    context = multiprocessing.get_context("fork")
    start = context.Event()
    processes = [
        context.Process(target=_open_repository_process, args=(str(database), start))
        for _ in range(8)
    ]
    for process in processes:
        process.start()
    start.set()
    for process in processes:
        assert_process_exit(process, timeout=15)

    with sqlite_connection(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1


def test_repository_delete_and_reopen_recreates_canonical_schema(tmp_path: Path) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    enqueue(repository, "revision-1")
    database.unlink()

    ForgeJobRepository(database)

    with sqlite_connection(database) as connection:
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
    with sqlite_connection(database) as connection:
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
        ForgeJobRepository(database, create=False)

    assert database.read_bytes() == before


def test_repository_rejects_weakened_receipt_constraint_and_trigger(tmp_path: Path) -> None:
    weakened = tmp_path / "weakened.sqlite3"
    ForgeJobRepository(weakened)
    with sqlite_connection(weakened) as connection:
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
        ForgeJobRepository(weakened, create=False)

    triggered = tmp_path / "triggered.sqlite3"
    ForgeJobRepository(triggered)
    with sqlite_connection(triggered) as connection:
        connection.execute(
            "CREATE TRIGGER unexpected AFTER INSERT ON forge_document_lifecycle_receipts "
            "BEGIN SELECT 1; END"
        )
    with pytest.raises(ForgeJobStorageError, match="schema|triggers"):
        ForgeJobRepository(triggered, create=False)


def test_repository_rejects_corrupt_foreign_and_future_schema(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not sqlite")
    corrupt.chmod(0o600)
    before = corrupt.read_bytes()
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(corrupt)
    assert corrupt.read_bytes() == before

    foreign = tmp_path / "foreign.sqlite3"
    with sqlite_connection(foreign) as connection:
        connection.execute("CREATE TABLE unrelated(value TEXT)")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(foreign, create=False)

    future = tmp_path / "future.sqlite3"
    with sqlite_connection(future) as connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(future, create=False)


@pytest.mark.parametrize("mutation", ["v5", "future", "column", "index", "view", "trigger"])
def test_repository_rebuilds_incompatible_disposable_cache(tmp_path: Path, mutation: str) -> None:
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    stale_job = enqueue(repository, "stale-revision")
    with sqlite_connection(database) as connection:
        if mutation == "v5":
            connection.execute("PRAGMA user_version=5")
        elif mutation == "future":
            connection.execute("PRAGMA user_version=99")
        elif mutation == "column":
            connection.execute("ALTER TABLE forge_jobs ADD COLUMN stale TEXT")
        elif mutation == "index":
            connection.execute("DROP INDEX forge_jobs_claim")
        elif mutation == "view":
            connection.execute("CREATE VIEW unexpected AS SELECT 1 AS value")
        else:
            connection.execute(
                "CREATE TRIGGER unexpected AFTER INSERT ON forge_jobs BEGIN SELECT 1; END"
            )

    rebuilt = ForgeJobRepository(database)

    with sqlite_connection(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM forge_jobs").fetchone()[0] == 0
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(ForgeJobNotFoundError):
        rebuilt.status(workspace_id="workspace-1", job_id=stale_job)
    new_job = enqueue(rebuilt, "current-revision")
    assert rebuilt.status(workspace_id="workspace-1", job_id=new_job)["state"] == "queued"
    reopened = ForgeJobRepository(database, create=False)
    assert reopened.status(workspace_id="workspace-1", job_id=new_job)["state"] == "queued"


@pytest.mark.parametrize("version", [0, 5, 99])
def test_repository_rebuilds_readable_noncanonical_cache(tmp_path: Path, version: int) -> None:
    database = tmp_path / "jobs.sqlite3"
    with sqlite_connection(database) as connection:
        connection.execute("CREATE TABLE stale_jobs(job_id TEXT PRIMARY KEY)")
        connection.execute("INSERT INTO stale_jobs VALUES ('obsolete')")
        connection.execute(f"PRAGMA user_version={version}")
    database.chmod(0o600)

    ForgeJobRepository(database)

    with sqlite_connection(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert (
            connection.execute("SELECT name FROM sqlite_master WHERE name='stale_jobs'").fetchone()
            is None
        )


@pytest.mark.parametrize("unsafe", ["mode", "hardlink", "symlink"])
def test_repository_does_not_discard_unsafe_stale_cache(tmp_path: Path, unsafe: str) -> None:
    database = tmp_path / "jobs.sqlite3"
    with sqlite_connection(database) as connection:
        connection.execute("PRAGMA user_version=5")
    database.chmod(0o600)
    original = database.read_bytes()
    if unsafe == "mode":
        database.chmod(0o644)
    elif unsafe == "hardlink":
        os.link(database, tmp_path / "linked.sqlite3")
    else:
        database.rename(tmp_path / "target.sqlite3")
        database.symlink_to(tmp_path / "target.sqlite3")

    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(database)

    assert database.read_bytes() == original


def test_repository_rejects_symlinked_database(tmp_path: Path) -> None:
    target = tmp_path / "target.sqlite3"
    target.touch()
    link = tmp_path / "jobs.sqlite3"
    link.symlink_to(target)
    with pytest.raises(ForgeJobStorageError):
        ForgeJobRepository(link)


def test_repository_rejects_replaced_database_before_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_storage

    """The instance-bound descriptor identity rejects a swap before SQLite gets a path."""
    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    replacement = tmp_path / "replacement.sqlite3"
    with sqlite_connection(replacement) as connection:
        connection.execute("CREATE TABLE replacement(value TEXT)")
    replacement.chmod(0o600)
    replacement.replace(database)

    def fail_connect(*_args: object, **_kwargs: object) -> Never:
        pytest.fail("SQLite opened replaced database")

    monkeypatch.setattr(repository_storage.sqlite3, "connect", fail_connect)

    with pytest.raises(ForgeJobStorageError, match="database was replaced"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_repository_rejects_unsafe_sidecar_before_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    target = tmp_path / "unsafe-sidecar"
    target.write_bytes(b"unsafe")
    target.chmod(0o600)
    database.with_name(f"{database.name}{suffix}").symlink_to(target)

    def fail_connect(*_args: object, **_kwargs: object) -> Never:
        pytest.fail("SQLite opened unsafe sidecar")

    monkeypatch.setattr(repository_storage.sqlite3, "connect", fail_connect)

    with pytest.raises(ForgeJobStorageError, match="unsafe"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


def test_repository_rejects_replaced_sidecar_after_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    sidecar = database.with_name(f"{database.name}-wal")
    sidecar.write_bytes(b"sidecar")
    sidecar.chmod(0o600)
    replacement = tmp_path / "replacement-wal"
    replacement.write_bytes(b"replacement")
    replacement.chmod(0o600)

    def replace_sidecar(*_args: object, **_kwargs: object) -> sqlite3.Connection:
        connection = sqlite3.Connection(database)
        try:
            replacement.replace(sidecar)
            return connection
        except BaseException:
            connection.close()
            raise

    monkeypatch.setattr(repository_storage.sqlite3, "connect", replace_sidecar)

    with pytest.raises(ForgeJobStorageError, match="sidecar was replaced"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_repository_rejects_replaced_initially_absent_sidecar_after_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    from contextunity.forge.jobs import repository_storage

    database = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(database)
    sidecar = database.with_name(f"{database.name}{suffix}")
    assert not sidecar.exists()
    replacement = tmp_path / f"replacement{suffix}"
    replacement.write_bytes(b"replacement")
    replacement.chmod(0o600)

    class ReplacingConnection(sqlite3.Connection):
        def __setattr__(self, name: str, value: object) -> None:
            if name == "row_factory" and sidecar.exists():
                replacement.replace(sidecar)
            super().__setattr__(name, value)

    def create_sidecar_after_sqlite_open(*_args: object, **_kwargs: object) -> sqlite3.Connection:
        connection = ReplacingConnection(database)
        sidecar.write_bytes(b"sqlite-created")
        sidecar.chmod(0o600)
        return connection

    monkeypatch.setattr(repository_storage.sqlite3, "connect", create_sidecar_after_sqlite_open)

    with pytest.raises(ForgeJobStorageError, match="sidecar was replaced"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))


@pytest.mark.parametrize(("suffix", "accepted"), [("-wal", False), ("-shm", True)])
def test_repository_allows_only_sqlite_shared_memory_hardlinks(
    tmp_path: Path, suffix: str, accepted: bool
) -> None:
    """Permit SQLite's shared-memory mapping alias without admitting WAL aliases."""
    database = tmp_path / "jobs.sqlite3"
    ForgeJobRepository(database)
    sidecar = database.with_name(f"{database.name}{suffix}")
    link = tmp_path / f"linked{suffix}"
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("SELECT 1")
        assert sidecar.is_file()
        os.link(sidecar, link)

        if accepted:
            repository = ForgeJobRepository(database)
            job_id = enqueue(repository, "shared-memory-link")
            assert repository.status(workspace_id="workspace-1", job_id=job_id)["state"] == "queued"
        else:
            with pytest.raises(ForgeJobStorageError, match="multiple links"):
                ForgeJobRepository(database)
    finally:
        connection.close()
        link.unlink(missing_ok=True)


@pytest.mark.parametrize("mutation", ["symlink", "replacement", "manifest"])
def test_repository_rejects_cache_directory_mutation_without_external_write(
    tmp_path: Path, mutation: str
) -> None:
    """The repository must keep every SQLite write inside its initially bound cache descriptor."""
    workspace_id = "a" * 24
    cache_dir = tmp_path / workspace_id
    cache_dir.mkdir(mode=0o700)
    manifest = cache_dir / "workspace-manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "common_dir": str(tmp_path / "common"),
                "common_dir_device": 1,
                "common_dir_inode": 2,
                "instance_token": "instance-1",
                "root": str(tmp_path / "root"),
                "version": 1,
                "workspace_id": workspace_id,
            }
        ),
        encoding="utf-8",
    )
    manifest.chmod(0o600)
    database = cache_dir / "forge-jobs.sqlite3"
    repository = ForgeJobRepository(database)
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    if mutation == "symlink":
        cache_dir.rename(tmp_path / "bound-cache")
        cache_dir.symlink_to(outside, target_is_directory=True)
    elif mutation == "replacement":
        cache_dir.rename(tmp_path / "bound-cache")
        cache_dir.mkdir(mode=0o700)
    else:
        manifest.write_text("{}", encoding="utf-8")
        manifest.chmod(0o600)

    with pytest.raises(ForgeJobStorageError, match="directory|manifest"):
        repository.status(workspace_id="workspace-1", job_id=str(uuid4()))

    assert not (outside / "forge-jobs.sqlite3").exists()
    if mutation == "replacement":
        assert not (cache_dir / "forge-jobs.sqlite3").exists()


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
