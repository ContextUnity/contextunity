from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, ClaimedJob, JobState, JobStatus
from contextunity.forge.jobs.errors import ForgeJobConflictError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.code_map import index_build, refresh_job
from contextunity.forge.workspace.code_map.index_types import JsonObject
from contextunity.forge.workspace.identity import LocalWorkspace

RefreshFailureMode = Literal["integrity", "foreign-key", "stale-claim"]
RefreshFailureErrorCode = Literal["invalid_code_map", "build_failed"]
RefreshHandler = Callable[[ClaimedJob], Awaitable[None]]


@dataclass(frozen=True)
class _RefreshFailureCase:
    name: str
    mode: RefreshFailureMode
    expected_state: JobState
    expected_error_code: RefreshFailureErrorCode


@dataclass(frozen=True)
class _MalformedFileExtractionsSchemaCase:
    name: str
    replacement_ddl: str


@dataclass(frozen=True)
class _RefreshHandlerContext:
    root: Path
    cache: Path
    target: Path
    workspace: LocalWorkspace
    repository: ForgeJobRepository
    claim: ClaimedJob
    revision: str


_REFRESH_FAILURE_CASES = (
    _RefreshFailureCase("integrity", "integrity", "failed", "invalid_code_map"),
    _RefreshFailureCase("foreign-key", "foreign-key", "failed", "invalid_code_map"),
    _RefreshFailureCase("stale-claim", "stale-claim", "queued", "build_failed"),
)

_MALFORMED_FILE_EXTRACTIONS_SCHEMA_CASES = (
    _MalformedFileExtractionsSchemaCase(
        "missing-required-columns",
        "CREATE TABLE file_extractions (path TEXT PRIMARY KEY)",
    ),
    _MalformedFileExtractionsSchemaCase(
        "path-blob",
        "CREATE TABLE file_extractions (path BLOB PRIMARY KEY, source_digest TEXT NOT NULL, "
        "language TEXT NOT NULL, extraction_version TEXT NOT NULL, schema_version TEXT NOT NULL, "
        "tool_version TEXT NOT NULL, payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
        "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, payload_bytes INTEGER NOT NULL, "
        "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)",
    ),
    _MalformedFileExtractionsSchemaCase(
        "source-digest-nullable",
        "CREATE TABLE file_extractions (path TEXT PRIMARY KEY, source_digest TEXT, "
        "language TEXT NOT NULL, extraction_version TEXT NOT NULL, schema_version TEXT NOT NULL, "
        "tool_version TEXT NOT NULL, payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
        "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, payload_bytes INTEGER NOT NULL, "
        "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)",
    ),
    _MalformedFileExtractionsSchemaCase(
        "path-not-primary-key",
        "CREATE TABLE file_extractions (path TEXT NOT NULL, source_digest TEXT NOT NULL, "
        "language TEXT NOT NULL, extraction_version TEXT NOT NULL, schema_version TEXT NOT NULL, "
        "tool_version TEXT NOT NULL, payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
        "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, payload_bytes INTEGER NOT NULL, "
        "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)",
    ),
    _MalformedFileExtractionsSchemaCase(
        "canonical-schema",
        "CREATE TABLE file_extractions (path TEXT PRIMARY KEY, source_digest TEXT NOT NULL, "
        "language TEXT NOT NULL, extraction_version TEXT NOT NULL, schema_version TEXT NOT NULL, "
        "tool_version TEXT NOT NULL, payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
        "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, payload_bytes INTEGER NOT NULL, "
        "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)",
    ),
)


def _claimed_refresh_handler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    workspace_id: str,
    owner: str,
    prior_database: bytes | None,
) -> _RefreshHandlerContext:
    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/worker.py", "def target() -> None: pass\n")
    target = cache / "code-map.sqlite"
    if prior_database is not None:
        target.write_bytes(prior_database)
    workspace = LocalWorkspace(root, root, cache, workspace_id)
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = "r" * 64
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner=owner)
    assert claim is not None
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)

    def desired_revision(_: Path) -> str:
        return revision

    monkeypatch.setattr(refresh_job, "desired_code_map_revision", desired_revision)
    return _RefreshHandlerContext(root, cache, target, workspace, repository, claim, revision)


def _registered_handler(context: _RefreshHandlerContext) -> RefreshHandler:
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, context.repository, context.workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    return handler


def _assert_durable_status(
    repository: ForgeJobRepository,
    claim: ClaimedJob,
    *,
    expected_state: JobState,
    expected_result_code: str | None,
    expected_error_code: str | None,
) -> JobStatus:
    status = repository.status(workspace_id=claim["workspace_id"], job_id=claim["job_id"])
    assert status is not None
    assert status["state"] == expected_state
    assert status["result_code"] == expected_result_code
    assert status["error_code"] == expected_error_code
    return status


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_case", _REFRESH_FAILURE_CASES, ids=lambda case: case.name)
async def test_registered_refresh_handler_validates_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_case: _RefreshFailureCase,
) -> None:
    context = _claimed_refresh_handler(
        tmp_path,
        monkeypatch,
        workspace_id="workspace-red",
        owner="worker-red",
        prior_database=b"prior-valid-database",
    )
    real_build = index_build.build

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        if failure_case.mode == "integrity":
            database.write_bytes(b"not-sqlite")
        elif failure_case.mode == "foreign-key":
            with sqlite3.connect(database) as connection:
                connection.executescript(
                    "PRAGMA foreign_keys=ON; CREATE TABLE nodes(id INTEGER PRIMARY KEY);"
                    "CREATE TABLE edges(node_id INTEGER REFERENCES nodes(id));"
                    "PRAGMA foreign_keys=OFF; INSERT INTO edges VALUES(999);"
                )
            return {"status": "rebuilt"}
        else:
            return real_build(_root, database, force=force)
        return {"status": "rebuilt"}

    monkeypatch.setattr(index_build, "build", adversarial_build)
    if failure_case.mode == "stale-claim":
        calls = 0
        original = context.repository.assert_claim_active

        def fenced(current: ClaimedJob) -> None:
            nonlocal calls
            calls += 1
            if calls > 1:
                raise ForgeJobConflictError("stale claim")
            original(current)

        monkeypatch.setattr(context.repository, "assert_claim_active", fenced)

    await _registered_handler(context)(context.claim)

    _assert_durable_status(
        context.repository,
        context.claim,
        expected_state=failure_case.expected_state,
        expected_result_code=None,
        expected_error_code=failure_case.expected_error_code,
    )
    assert context.target.read_bytes() == b"prior-valid-database"
    assert list(context.cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "schema_case",
    _MALFORMED_FILE_EXTRACTIONS_SCHEMA_CASES,
    ids=lambda case: case.name,
)
async def test_registered_refresh_handler_rejects_malformed_file_extractions_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    schema_case: _MalformedFileExtractionsSchemaCase,
) -> None:
    context = _claimed_refresh_handler(
        tmp_path,
        monkeypatch,
        workspace_id="workspace-malformed-extractions",
        owner="worker-malformed",
        prior_database=None,
    )
    index_build.build(context.root, context.target, force=True)
    prior_database = context.target.read_bytes()
    real_build = index_build.build

    def adversarial_build(
        build_root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        result = real_build(build_root, database, force=force, reuse_database=reuse_database)
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.executescript(f"DROP TABLE file_extractions;{schema_case.replacement_ddl};")
            connection.commit()
        return result

    monkeypatch.setattr(index_build, "build", adversarial_build)

    await _registered_handler(context)(context.claim)

    _assert_durable_status(
        context.repository,
        context.claim,
        expected_state="failed",
        expected_result_code=None,
        expected_error_code="invalid_code_map",
    )
    assert context.target.read_bytes() == prior_database
    with sqlite3.connect(context.target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT path FROM file_extractions").fetchone() is not None
    assert list(context.cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_registered_refresh_handler_rejects_altered_canonical_index_ddl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = _claimed_refresh_handler(
        tmp_path,
        monkeypatch,
        workspace_id="workspace-malformed-index",
        owner="worker-malformed-index",
        prior_database=None,
    )
    index_build.build(context.root, context.target, force=True)
    prior_database = context.target.read_bytes()
    real_build = index_build.build

    def adversarial_build(
        build_root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        result = real_build(build_root, database, force=force, reuse_database=reuse_database)
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")
            connection.commit()
        return result

    monkeypatch.setattr(index_build, "build", adversarial_build)

    await _registered_handler(context)(context.claim)

    _assert_durable_status(
        context.repository,
        context.claim,
        expected_state="failed",
        expected_result_code=None,
        expected_error_code="invalid_code_map",
    )
    assert context.target.read_bytes() == prior_database
    assert list(context.cache.glob(".code-map.*.sqlite")) == []
