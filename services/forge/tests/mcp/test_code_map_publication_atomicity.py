from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.contracts import ClaimedJob
from contextunity.forge.workspace.code_map import (
    code_map_publication,
    index_builder,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject


@pytest.mark.parametrize(
    ("metadata_key", "invalid_value"),
    [
        ("schema_version", "4"),
        ("index_version", "wrong"),
        ("root", "/wrong/root"),
        ("worktree_fingerprint", "0" * 64),
        ("corpus_hash", "0" * 64),
    ],
)
def test_refresh_publication_rejects_semantically_wrong_staged_database(
    tmp_path: Path,
    metadata_key: str,
    invalid_value: str,
) -> None:
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.semantic-red.sqlite"
    target.write_bytes(b"prior-valid")

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        result = index_builder.build(_root, database, force=force, reuse_database=reuse_database)
        with sqlite3.connect(database) as connection:
            connection.execute(
                "UPDATE metadata SET value=? WHERE key=?",
                (invalid_value, metadata_key),
            )
            connection.commit()
        return result

    with pytest.raises(ForgeJobHandlerError, match="invalid_code_map"):
        refresh_job.build_validate_and_publish_code_map(
            root,
            temporary,
            target,
            build=adversarial_build,
            claim_guard=lambda: None,
        )
    assert target.read_bytes() == b"prior-valid"
    assert not temporary.exists()


def test_refresh_publication_requires_repository_owned_fenced_effect(tmp_path: Path) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.errors import ForgeJobConflictError
    from contextunity.forge.jobs.repository import ForgeJobRepository

    def claimed(repository: ForgeJobRepository, revision: str) -> ClaimedJob:
        queued = repository.enqueue(
            workspace_id="workspace-red",
            kind=CODE_MAP_REFRESH_KIND,
            resource_key="workspace-red",
            revision=revision,
            payload={},
        )
        claim = repository.claim(workspace_id="workspace-red", owner=f"worker-{revision}")
        assert claim is not None and claim["job_id"] == queued["job_id"]
        return claim

    target = tmp_path / "published.sqlite"
    target.write_bytes(b"prior")

    stale_repository = ForgeJobRepository(tmp_path / "stale-jobs.sqlite3")
    stale_claim = claimed(stale_repository, "stale")
    stale_repository.supersede(stale_claim, result_code="successor")
    stale_effect_called = False

    def stale_effect() -> None:
        nonlocal stale_effect_called
        stale_effect_called = True
        target.write_bytes(b"stale")

    def restore_prior() -> None:
        target.write_bytes(b"prior")

    with pytest.raises(ForgeJobConflictError):
        stale_repository.complete_with_fenced_effect(
            stale_claim,
            result_code="rebuilt",
            effect=stale_effect,
            rollback=restore_prior,
        )
    assert stale_effect_called is False
    assert target.read_bytes() == b"prior"

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    claim = claimed(repository, "current")

    def failed_effect() -> None:
        target.write_bytes(b"partial")
        raise RuntimeError("after physical replace")

    with pytest.raises(RuntimeError, match="physical replace"):
        repository.complete_with_fenced_effect(
            claim,
            result_code="rebuilt",
            effect=failed_effect,
            rollback=restore_prior,
        )
    status = repository.status(workspace_id="workspace-red", job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"
    assert target.read_bytes() == b"prior"

    def publish_current() -> None:
        target.write_bytes(b"current")

    repository.complete_with_fenced_effect(
        claim,
        result_code="rebuilt",
        effect=publish_current,
        rollback=restore_prior,
    )
    status = repository.status(workspace_id="workspace-red", job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == "rebuilt"
    assert target.read_bytes() == b"current"


def test_fenced_effect_preserves_backup_and_surfaces_primary_and_rollback_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill rollback-error masking and unconditional deletion of the last good artifact."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.repository import ForgeJobRepository

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    repository.enqueue(
        workspace_id="workspace-dual-failure",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-dual-failure",
        revision="dual-failure",
        payload={},
    )
    claim = repository.claim(workspace_id="workspace-dual-failure", owner="publisher")
    assert claim is not None
    target = tmp_path / "code-map.sqlite"
    staged = tmp_path / "staged.sqlite"
    backup = tmp_path / ".code-map.previous.sqlite"
    target.write_bytes(b"last-good")
    staged.write_bytes(b"candidate")
    original_replace = Path.replace

    def effect() -> None:
        os.link(target, backup)
        staged.replace(target)
        raise RuntimeError("primary publication failed")

    def restore_backup() -> None:
        backup.replace(target)

    def fail_backup_restore(self: Path, destination: str | Path) -> Path:
        if self == backup:
            raise OSError("rollback replace failed")
        return original_replace(self, destination)

    monkeypatch.setattr(Path, "replace", fail_backup_restore)
    with pytest.raises(BaseExceptionGroup) as raised:
        repository.complete_with_fenced_effect(
            claim,
            result_code="rebuilt",
            effect=effect,
            rollback=restore_backup,
        )

    failures = [str(error) for error in raised.value.exceptions]
    assert failures == ["primary publication failed", "rollback replace failed"]
    assert backup.read_bytes() == b"last-good"
    assert target.read_bytes() == b"candidate"
    status = repository.status(workspace_id="workspace-dual-failure", job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"


@pytest.mark.parametrize("failure", ["file-sync", "directory-sync"])
def test_backup_restore_retains_last_good_artifact_when_durability_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    target = tmp_path / "code-map.sqlite"
    backup = tmp_path / ".code-map.previous.sqlite"
    target.write_bytes(b"candidate")
    backup.write_bytes(b"last-good")
    if failure == "file-sync":

        def fail_file_sync(_path: Path) -> None:
            raise OSError("file sync failed")

        monkeypatch.setattr(
            code_map_publication,
            "_fsync_file",
            fail_file_sync,
        )
    else:
        calls = 0
        real_sync = code_map_publication.fsync_directory

        def fail_after_restore(path: Path) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("directory sync failed")
            real_sync(path)

        monkeypatch.setattr(code_map_publication, "fsync_directory", fail_after_restore)

    with pytest.raises(OSError, match="sync failed"):
        code_map_publication.restore_backup(backup, target)

    assert backup.read_bytes() == b"last-good"
    assert target.read_bytes() == b"last-good"


def test_repository_fenced_effect_holds_claim_through_publication_and_terminal_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LIFE-R1 / CL-R1: SQLite writer admission cannot cross the publication fence."""
    import threading

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.errors import ForgeJobConflictError
    from contextunity.forge.jobs.repository import ForgeJobRepository

    repository_path = tmp_path / "jobs.sqlite3"
    repository = ForgeJobRepository(repository_path)
    target = tmp_path / "code-map.sqlite"
    target.write_bytes(b"prior")
    repository.enqueue(
        workspace_id="workspace-fence",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-fence",
        revision="revision-fence",
        payload={},
    )
    claim = repository.claim(workspace_id="workspace-fence", owner="publisher")
    assert claim is not None
    contender = ForgeJobRepository(repository_path)
    effect_entered = threading.Event()
    release_effect = threading.Event()
    contender_supersede_started = threading.Event()
    writer_lock_admission = threading.Event()
    writer_finished = threading.Event()
    writer_errors: list[BaseException] = []
    publisher_errors: list[BaseException] = []
    connect = sqlite3.connect

    def report_writer_lock_admission(
        action: int,
        operation: str | None,
        _argument: str | None,
        _database: str | None,
        _source: str | None,
    ) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and operation == "BEGIN":
            writer_lock_admission.set()
        return sqlite3.SQLITE_OK

    def connect_with_writer_lock_admission(
        database: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        timeout: float = 5.0,
    ) -> sqlite3.Connection:
        connection = connect(database, timeout=timeout)
        if contender_supersede_started.is_set():
            connection.set_authorizer(report_writer_lock_admission)
        return connection

    monkeypatch.setattr(sqlite3, "connect", connect_with_writer_lock_admission)

    def publish() -> None:
        try:

            def effect() -> None:
                target.write_bytes(b"published")
                effect_entered.set()
                release_effect.wait(timeout=5)

            def rollback() -> None:
                target.write_bytes(b"prior")

            repository.complete_with_fenced_effect(
                claim,
                result_code="rebuilt",
                effect=effect,
                rollback=rollback,
            )
        except BaseException as error:
            publisher_errors.append(error)

    def compete() -> None:
        try:
            contender_supersede_started.set()
            contender.supersede(claim, result_code="competing-writer")
        except BaseException as error:
            writer_errors.append(error)
        finally:
            writer_finished.set()

    competitor = threading.Thread(target=compete)
    publisher = threading.Thread(target=publish)
    publisher.start()
    try:
        assert effect_entered.wait(timeout=5)
        competitor.start()
        assert writer_lock_admission.wait(timeout=5)
        assert not writer_finished.is_set(), "SQLite writer admission crossed the publication fence"
    finally:
        release_effect.set()
        publisher.join(timeout=5)
        if competitor.ident is not None:
            competitor.join(timeout=5)
        assert not publisher.is_alive() and not competitor.is_alive()

    assert publisher_errors == []
    assert len(writer_errors) == 1 and isinstance(writer_errors[0], ForgeJobConflictError)
    status = repository.status(workspace_id="workspace-fence", job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert target.read_bytes() == b"published"


@pytest.mark.parametrize(
    ("object_kind", "statement"),
    [
        ("table", "DROP TABLE files"),
        ("file-extractions", "DROP TABLE file_extractions"),
        (
            "file-extractions-wrong-kind",
            "DROP TABLE file_extractions; CREATE VIEW file_extractions AS SELECT 1",
        ),
        ("view", "DROP VIEW edge_relations"),
        ("index", "DROP INDEX nodes_name"),
        ("fts", "DROP TABLE node_search"),
    ],
)
def test_refresh_publication_rejects_missing_required_projection(
    tmp_path: Path,
    object_kind: str,
    statement: str,
) -> None:
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / f"workspace-{object_kind}"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.projection-red.sqlite"
    target.write_bytes(b"prior-valid")

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        result = index_builder.build(_root, database, force=force, reuse_database=reuse_database)
        with sqlite3.connect(database) as connection:
            connection.executescript(statement)
            connection.commit()
        return result

    with pytest.raises(ForgeJobHandlerError, match="invalid_code_map"):
        refresh_job.build_validate_and_publish_code_map(
            root,
            temporary,
            target,
            build=adversarial_build,
            claim_guard=lambda: None,
        )
    assert target.read_bytes() == b"prior-valid"
    assert not temporary.exists()


@pytest.mark.parametrize(
    "statement",
    ["INSERT INTO node_search(node_search) VALUES('delete-all')", "DELETE FROM edges"],
)
def test_refresh_publication_rejects_semantic_shell_missing_projection_rows(
    tmp_path: Path,
    statement: str,
) -> None:
    """Kill mutations that retain valid schema/metadata while erasing projections."""
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-semantic-shell"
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
    temporary = cache / ".code-map.semantic-shell.sqlite"
    target.write_bytes(b"prior-valid")

    def semantic_shell_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        result = index_builder.build(_root, database, force=force, reuse_database=reuse_database)
        with sqlite3.connect(database) as connection:
            connection.execute(statement)
            connection.commit()
            assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return result

    with pytest.raises(ForgeJobHandlerError, match="invalid_code_map"):
        refresh_job.build_validate_and_publish_code_map(
            root,
            temporary,
            target,
            build=semantic_shell_build,
            claim_guard=lambda: None,
        )
    assert target.read_bytes() == b"prior-valid"
    assert not temporary.exists()


def test_refresh_publication_accepts_exactly_empty_canonical_corpus(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-empty-corpus"
    (root / "services").mkdir(parents=True)
    cache = secure_cache_directory(root / ".cache")
    target = cache / "code-map.sqlite"

    result = refresh_job.build_validate_and_publish_code_map(
        root,
        cache / ".code-map.empty.sqlite",
        target,
        claim_guard=lambda: None,
    )

    assert result == "rebuilt"
    with sqlite3.connect(target) as connection:
        assert index_builder.semantic_inventory(connection)["counts"] == {
            "files": 0,
            "nodes": 0,
            "relations": 0,
            "errors": 0,
            "resolution_coverage": 0,
            "search_entries": 0,
        }
