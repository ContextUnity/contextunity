from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import TracebackType
from typing import ClassVar, Literal

import pytest
from support.code_map_crash_scenario import (
    run_code_map_crash_subprocess,
    run_code_map_handler,
)
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.contracts import ClaimedJob, JobState
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.code_map import (
    code_map_publication,
    index_builder,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject
from contextunity.forge.workspace.identity import LocalWorkspace


class ReceiptRejectingRepository(ForgeJobRepository):
    """Typed repository double for the post-publication receipt fault seam."""

    reject_success_receipt: ClassVar[bool] = False

    @staticmethod
    def _event(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: JobState,
        now: float,
        *,
        result_code: str | None = None,
        error_code: str | None = None,
    ) -> None:
        if state == "succeeded" and ReceiptRejectingRepository.reject_success_receipt:
            raise sqlite3.OperationalError("primary receipt failed")
        ForgeJobRepository._event(
            connection,
            row,
            state,
            now,
            result_code=result_code,
            error_code=error_code,
        )


def test_repository_recovery_rebuilds_stale_post_publication_crash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-stale-crash"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    write_test_file(root, "services/demo/owner.py", "def published_owner() -> None: pass\n")

    repository_path = cache / "jobs.sqlite3"
    repository = ForgeJobRepository(repository_path)
    queued = repository.enqueue(
        workspace_id="workspace-stale-crash",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-stale-crash",
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id="workspace-stale-crash", owner="worker-crash")
    assert claim is not None and claim["job_id"] == queued["job_id"]

    crash_request = cache / "crash-after-publish-directory-sync.json"
    crash_request.write_text(
        json.dumps(
            {
                "mode": "after-publish-directory-sync",
                "database": str(repository_path),
                "claim": claim,
                "root": str(root),
                "cache": str(cache),
                "target": str(target),
                "workspace_id": "workspace-stale-crash",
            }
        ),
        encoding="utf-8",
    )
    process = run_code_map_crash_subprocess(crash_request)
    assert process.returncode == 92, process.stdout + process.stderr
    assert index_builder.is_current(root, target)
    status = repository.status(workspace_id="workspace-stale-crash", job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"
    write_test_file(root, "services/demo/owner.py", "def latest_owner() -> None: pass\n")
    assert not index_builder.is_current(root, target)
    assert repository.recover_interrupted(workspace_id="workspace-stale-crash") == 1
    recovered = repository.claim(workspace_id="workspace-stale-crash", owner="worker-recovered")
    assert recovered is not None
    build_calls = 0
    real_build = refresh_job.index_builder.build

    def counted_build(
        build_root: Path,
        database: Path | None = None,
        force: bool = False,
        *,
        reuse_database: Path | None = None,
    ) -> JsonObject:
        nonlocal build_calls
        build_calls += 1
        return real_build(build_root, database, force, reuse_database=reuse_database)

    monkeypatch.setattr(refresh_job.index_builder, "build", counted_build)
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    workspace = LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=cache,
        workspace_id="workspace-stale-crash",
    )
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(run_code_map_handler(handler, recovered))
    status = repository.status(workspace_id="workspace-stale-crash", job_id=claim["job_id"])
    assert status is not None and status["state"] == "superseded"
    successor = repository.claim(workspace_id="workspace-stale-crash", owner="worker-rebuild")
    assert successor is not None
    asyncio.run(run_code_map_handler(handler, successor))
    status = repository.status(workspace_id="workspace-stale-crash", job_id=successor["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == "rebuilt"
    assert build_calls == 1
    assert index_builder.is_current(root, target)


def test_repository_recovery_rebuilds_semantic_shell_missing_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill recovery that trusts current metadata after FTS and relations are erased."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-recovery-shell"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(
        root,
        "services/demo/owner.py",
        """
        def callee() -> None:
            pass

        def caller() -> None:
            callee()
        """,
    )
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    with sqlite3.connect(target) as connection:
        connection.execute("INSERT INTO node_search(node_search) VALUES('delete-all')")
        connection.execute("DELETE FROM edges")
        connection.commit()
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)

    workspace = LocalWorkspace(root, root, cache, "workspace-recovery-shell")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    first_claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-crashed")
    assert first_claim is not None
    assert repository.recover_interrupted(workspace_id=workspace.workspace_id) == 1
    recovered = repository.claim(workspace_id=workspace.workspace_id, owner="worker-recovered")
    assert recovered is not None and recovered["attempt"] == 2

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(run_code_map_handler(handler, recovered))

    status = repository.status(workspace_id=workspace.workspace_id, job_id=recovered["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == "rebuilt"
    with sqlite3.connect(target) as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM node_search WHERE node_search MATCH 'caller'"
            ).fetchone()[0]
            > 0
        )
        assert connection.execute("SELECT count(*) FROM edge_relations").fetchone()[0] > 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure_mode", "has_prior_generation"),
    [
        ("terminal-row", True),
        ("event", True),
        ("prune", True),
        ("first-generation-terminal-row", False),
    ],
)
async def test_refresh_handler_compensates_post_effect_sqlite_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: Literal["terminal-row", "event", "prune", "first-generation-terminal-row"],
    has_prior_generation: bool,
) -> None:
    """A durable-record failure compensates published or first-generation targets."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / f"workspace-{failure_mode}"
    cache = secure_cache_directory(root / ".cache")
    source = "services/demo/owner.py"
    target = cache / "code-map.sqlite"
    if has_prior_generation:
        write_test_file(root, source, "def prior_generation() -> None: pass\n")
        index_builder.build(root, target, force=True)
        prior = target.read_bytes()
    else:
        prior = None
    write_test_file(root, source, "def unpublished_generation() -> None: pass\n")
    workspace = LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=cache,
        workspace_id=f"workspace-{failure_mode}",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    requested_revision = refresh_job.desired_code_map_revision(root)
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=requested_revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-post-effect")
    assert claim is not None and claim["job_id"] == queued["job_id"]
    if failure_mode in {"terminal-row", "first-generation-terminal-row"}:
        statement = """
            CREATE TRIGGER reject_succeeded_row
            BEFORE UPDATE OF state ON forge_jobs
            WHEN NEW.state = 'succeeded'
            BEGIN SELECT RAISE(ABORT, 'terminal row failed'); END
        """
        with sqlite3.connect(repository.database) as connection:
            connection.execute(statement)
    elif failure_mode == "event":
        statement = """
            CREATE TRIGGER reject_succeeded_event
            BEFORE INSERT ON forge_job_events
            WHEN NEW.state = 'succeeded'
            BEGIN SELECT RAISE(ABORT, 'terminal event failed'); END
        """
        with sqlite3.connect(repository.database) as connection:
            connection.execute(statement)
    else:
        fail_once = [True]

        def fail_prune(connection: sqlite3.Connection, _now: float) -> None:
            if fail_once[0]:
                fail_once[0] = False
                connection.execute("SELECT missing_post_effect_prune_function()")

        monkeypatch.setattr(repository, "_prune", fail_prune)

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "queued"
    if has_prior_generation:
        assert target.read_bytes() == prior
        with sqlite3.connect(target) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            schema_version = connection.execute(
                "SELECT value FROM metadata WHERE key='schema_version'"
            ).fetchone()
            assert schema_version
    else:
        assert not target.exists()
    with sqlite3.connect(repository.database) as connection:
        states = [
            str(row[0])
            for row in connection.execute(
                "SELECT state FROM forge_job_events WHERE job_id=? ORDER BY event_seq",
                (claim["job_id"],),
            )
        ]
    assert "succeeded" not in states
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_refresh_handler_compensates_sqlite_commit_failure_after_effect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import repository_storage
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-commit"
    cache = secure_cache_directory(root / ".cache")
    source = "services/demo/owner.py"
    write_test_file(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    write_test_file(root, source, "def unpublished_generation() -> None: pass\n")
    workspace = LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=cache,
        workspace_id="workspace-commit",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-commit")
    assert claim is not None and claim["job_id"] == queued["job_id"]
    original_connect = repository_storage.sqlite3.connect
    fail_commit = [True]
    effect_completed = [False]
    original_replace = Path.replace
    syncs: list[tuple[str, str]] = []

    class CommitFailingConnection(sqlite3.Connection):
        def __exit__(
            self,
            exc_type: type[BaseException] | None,
            exc_value: BaseException | None,
            traceback: TracebackType | None,
        ) -> Literal[False]:
            if effect_completed[0] and fail_commit[0] and exc_type is None:
                fail_commit[0] = False
                self.rollback()
                raise sqlite3.OperationalError("simulated terminal commit failure")
            return super().__exit__(exc_type, exc_value, traceback)

    def failing_connect(
        database: str | os.PathLike[str], *, timeout: float = 5.0, uri: bool = False
    ) -> sqlite3.Connection:
        return original_connect(
            database,
            timeout=timeout,
            factory=CommitFailingConnection,
            uri=uri,
        )

    def mark_effect_completed(self: Path, destination: str | Path) -> Path:
        result = original_replace(self, destination)
        if self.name.startswith(".code-map.") and Path(destination) == target:
            effect_completed[0] = True
        return result

    monkeypatch.setattr(repository_storage.sqlite3, "connect", failing_connect)
    monkeypatch.setattr(Path, "replace", mark_effect_completed)
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)

    def record_file_sync(path: Path) -> None:
        syncs.append(("file", path.name))

    def record_directory_sync(path: Path) -> None:
        syncs.append(("directory", path.name))

    monkeypatch.setattr(code_map_publication, "_fsync_file", record_file_sync)
    monkeypatch.setattr(code_map_publication, "fsync_directory", record_directory_sync)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert effect_completed == [True]
    assert status is not None and status["state"] == "queued"
    assert target.read_bytes() == prior
    assert syncs[0][0] == "file" and syncs[0][1].startswith(".code-map.")
    assert syncs[0][0] == "file"
    assert ("file", "code-map.sqlite") in syncs
    assert syncs[-1][0] == "directory"
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    with sqlite3.connect(repository.database) as connection:
        states = [
            str(row[0])
            for row in connection.execute(
                "SELECT state FROM forge_job_events WHERE job_id=? ORDER BY event_seq",
                (claim["job_id"],),
            )
        ]
    assert "succeeded" not in states
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_refresh_handler_preserves_backup_and_surfaces_dual_rollback_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-handler-dual-failure"
    cache = secure_cache_directory(root / ".cache")
    source = "services/demo/owner.py"
    write_test_file(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    write_test_file(root, source, "def candidate_generation() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-handler-dual-failure")
    repository = ReceiptRejectingRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-dual-failure")
    assert claim is not None
    backup = cache / f".code-map.{claim['job_id']}.previous.sqlite"
    surfaced: list[BaseException] = []
    monkeypatch.setattr(ReceiptRejectingRepository, "reject_success_receipt", True)

    def reject_restored_target_sync(path: Path) -> None:
        if ReceiptRejectingRepository.reject_success_receipt and path == target:
            raise OSError("rollback replace failed")

    original_fail = repository.fail

    def capture_failure(
        failed_claim: ClaimedJob,
        *,
        error_code: str,
        retryable: bool,
    ) -> None:
        error = sys.exception()
        assert error is not None
        surfaced.append(error)
        original_fail(failed_claim, error_code=error_code, retryable=retryable)

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(repository, "fail", capture_failure)
    monkeypatch.setattr(code_map_publication, "_fsync_file", reject_restored_target_sync)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    assert len(surfaced) == 1 and isinstance(surfaced[0], BaseExceptionGroup)
    assert backup.read_bytes() == prior
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "queued"
