from __future__ import annotations

import ast
import asyncio
import importlib
import inspect
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from support.canonical_git import CanonicalGit

from contextunity.forge.jobs.contracts import ClaimedJob
from contextunity.forge.workspace import (
    code_map_currentness,
    code_map_service,
    code_map_verification,
)
from contextunity.forge.workspace import code_map_query as query_runtime
from contextunity.forge.workspace import service as workspace_service
from contextunity.forge.workspace.code_map import (
    code_map_publication,
    index_build,
    index_builder,
    index_queries,
)
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError
from contextunity.forge.workspace.identity import LocalWorkspace
from contextunity.forge.workspace.source_snapshot import SourceSnapshot


def _seed_canonical_git(root: Path, monkeypatch: pytest.MonkeyPatch) -> CanonicalGit:
    git = CanonicalGit.bind(root, monkeypatch)
    git.setup("add", ".")
    git.setup("commit", "-m", "baseline")
    return git


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def _run_code_map_crash_scenario(request_path: Path) -> None:
    """Run a real publication crash from a fresh interpreter."""
    request = json.loads(request_path.read_text(encoding="utf-8"))
    database = Path(request["database"])
    claim = request["claim"]
    mode = request["mode"]

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job

    if mode == "after-replace":
        source = Path(request["source"])
        target = Path(request["target"])
        repository = ForgeJobRepository(database)

        def effect() -> None:
            source.replace(target)
            os._exit(91)

        repository.complete_with_fenced_effect(
            claim,
            result_code="rebuilt",
            effect=effect,
            rollback=lambda: None,
        )
        raise AssertionError("crash scenario unexpectedly completed")

    root = Path(request["root"])
    cache = Path(request["cache"])
    target = Path(request["target"])
    workspace_id = str(request["workspace_id"])
    repository = ForgeJobRepository(database)
    workspace = LocalWorkspace(root, root, cache, workspace_id)
    refresh_job.require_local_mcp_write_contract = lambda: None
    registry = ForgeJobRegistry()

    if mode == "before-replace":
        import signal

        original_replace = Path.replace

        def kill_before_replace(self: Path, destination: str | Path) -> Path:
            if self.name.startswith(".code-map.") and Path(destination) == target:
                os.kill(os.getpid(), signal.SIGKILL)
            return original_replace(self, destination)

        Path.replace = kill_before_replace
    elif mode == "after-publish-directory-sync":
        original_sync_directory = code_map_publication.fsync_directory
        sync_count = 0

        def exit_after_published_namespace(path: Path) -> None:
            nonlocal sync_count
            original_sync_directory(path)
            sync_count += 1
            if sync_count == 2:
                os._exit(92)

        code_map_publication.fsync_directory = exit_after_published_namespace
    else:
        raise ValueError(f"unknown crash scenario: {mode}")

    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(handler(claim))
    raise AssertionError("crash scenario unexpectedly completed")


def _run_code_map_crash_subprocess(request_path: Path) -> subprocess.CompletedProcess[str]:
    """Dispatch an isolated crash scenario without inheriting pytest threads."""
    return subprocess.run(
        [sys.executable, __file__, "--code-map-crash-scenario", str(request_path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_query_shards_do_not_import_the_compatibility_facade() -> None:
    """Keep compatibility imports at public boundaries, never inside query owners."""
    shard_dir = Path(index_queries.__file__).parent
    offenders: list[str] = []
    for shard_path in sorted(shard_dir.glob("index_query_*.py")):
        tree = ast.parse(shard_path.read_text(encoding="utf-8"), filename=str(shard_path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            direct_facade_import = node.level == 1 and node.module == "index_queries"
            package_facade_import = (
                node.level == 1
                and node.module is None
                and any(alias.name == "index_queries" for alias in node.names)
            )
            if direct_facade_import or package_facade_import:
                offenders.append(shard_path.name)
    assert offenders == []


def test_changed_set_and_refresh_owners_do_not_form_a_code_map_facade_cycle() -> None:
    """Keep the query owner on leaf changed-set and refresh dependencies."""
    from contextunity.forge.workspace import checkpoint_admission, code_map_operations

    def imported_modules(path: Path) -> set[tuple[int, str]]:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        return {
            (node.level, node.module or "")
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        }

    assert (1, "checkpoint_admission") not in imported_modules(Path(code_map_operations.__file__))
    assert (1, "code_map_service") not in imported_modules(Path(checkpoint_admission.__file__))


def test_code_map_persists_compact_logical_relations(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/worker.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
            target()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"

    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        edge_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(edges)")}
        assert {
            "src_node_id",
            "dst_node_id",
            "occurrence_count",
        } <= edge_columns, "compact logical edge schema is missing"

        edge_kinds = {str(row[0]) for row in connection.execute("SELECT DISTINCT kind FROM edges")}
        duplicate_relations = int(
            connection.execute(
                "SELECT count(*) FROM ("
                "SELECT src_node_id, dst_node_id, kind FROM edges "
                "GROUP BY src_node_id, dst_node_id, kind HAVING count(*) > 1"
                ")"
            ).fetchone()[0]
        )
        repeated_call = connection.execute(
            "SELECT edges.occurrence_count, edges.path, edges.line, edges.evidence "
            "FROM edges "
            "JOIN nodes AS src ON src.node_id = edges.src_node_id "
            "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id "
            "WHERE src.name = 'caller' AND dst.name = 'target' AND edges.kind = 'calls'"
        ).fetchone()
        foreign_key_errors = list(connection.execute("PRAGMA foreign_key_check"))
        target = index_queries.explain(connection, "function:target")

    assert "owns" not in edge_kinds
    assert {"contains", "defines"} <= edge_kinds
    assert duplicate_relations == 0
    assert repeated_call is not None
    assert int(repeated_call[0]) == 2
    assert (str(repeated_call[1]), int(repeated_call[2]), str(repeated_call[3])) == (
        "services/demo/worker.py",
        6,
        "services.demo.worker.target",
    )
    assert foreign_key_errors == []
    assert any(
        owner["kind"] == "component" and owner["path"] == "services/demo"
        for owner in target["ownership"]
    )


def test_identical_raw_relation_occurrences_are_not_lost_before_aggregation(tmp_path: Path) -> None:
    _write(tmp_path, "services/demo/target.py", "def target() -> None: pass\n")
    _write(
        tmp_path,
        "services/demo/caller.py",
        "from .target import target, target\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"

    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        occurrence_count = connection.execute(
            "SELECT edges.occurrence_count FROM edges "
            "JOIN nodes AS src ON src.node_id = edges.src_node_id "
            "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id "
            "WHERE src.kind = 'module' AND src.path = 'services/demo/caller.py' "
            "AND dst.qualname = 'services.demo.target.target' AND edges.kind = 'imports'"
        ).fetchone()

    assert occurrence_count == (2,)


def test_same_service_method_across_packages_never_guesses_a_client_rpc_edge(
    tmp_path: Path,
) -> None:
    for package in ("alpha", "beta"):
        _write(
            tmp_path,
            f"packages/core/protos/{package}.proto",
            f"""
            syntax = "proto3";
            package {package};
            message Request {{}}
            message Response {{}}
            service DemoService {{ rpc Ping(Request) returns (Response); }}
            """,
        )
    _write(
        tmp_path,
        "services/demo/client.py",
        "def send(demo_stub, request):\n    return demo_stub.Ping(request)\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"

    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        rpc_edges = connection.execute(
            "SELECT edges.id FROM edges WHERE edges.path = 'services/demo/client.py' "
            "AND edges.kind = 'calls_rpc'"
        ).fetchall()

    assert rpc_edges == []


@pytest.mark.parametrize(
    "failure_mode",
    ["integrity", "foreign-key", "build-failure", "stale-claim"],
)
def test_refresh_job_never_replaces_prior_database_on_invalid_or_unfenced_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: str,
) -> None:
    from contextunity.forge.jobs.errors import ForgeJobConflictError, ForgeJobHandlerError
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.red.sqlite"
    target.write_bytes(b"prior-valid-database")
    publish = getattr(refresh_job, "build_validate_and_publish_code_map", None)
    assert callable(publish), "refresh-job validated publication owner is missing"
    monkeypatch.setattr(
        "contextunity.forge.config.get_config",
        lambda: SimpleNamespace(code_map_cache_reuse_enabled=True),
    )

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, str]:
        assert force is True
        assert reuse_database == target
        if failure_mode == "build-failure":
            raise RuntimeError("build failed")
        if failure_mode == "integrity":
            database.write_bytes(b"not-a-sqlite-database")
        elif failure_mode == "foreign-key":
            with sqlite3.connect(database) as connection:
                connection.executescript(
                    "CREATE TABLE nodes(node_id INTEGER PRIMARY KEY);"
                    "CREATE TABLE edges(src_node_id INTEGER REFERENCES nodes(node_id));"
                    "INSERT INTO edges(src_node_id) VALUES (999);"
                )
        else:
            index_builder.build(_root, database, force=True)
        return {"status": "rebuilt"}

    def claim_guard() -> None:
        if failure_mode == "stale-claim":
            raise ForgeJobConflictError("stale claim")

    with pytest.raises((RuntimeError, ForgeJobConflictError, ForgeJobHandlerError)):
        publish(
            root,
            temporary,
            target,
            build=adversarial_build,
            claim_guard=claim_guard,
        )

    assert target.read_bytes() == b"prior-valid-database"
    assert not temporary.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_mode", ["integrity", "foreign-key", "stale-claim"])
async def test_registered_refresh_handler_validates_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: str,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.errors import ForgeJobConflictError
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    target = cache / "code-map.sqlite"
    target.write_bytes(b"prior-valid-database")
    workspace = LocalWorkspace(
        root=root, workspace_root=root, cache_dir=cache, workspace_id="workspace-red"
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = "r" * 64
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-red")
    assert claim is not None
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(refresh_job, "desired_code_map_revision", lambda _root: revision)

    real_build = refresh_job.index_builder.build

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, str]:
        if failure_mode == "integrity":
            database.write_bytes(b"not-sqlite")
        elif failure_mode == "foreign-key":
            with sqlite3.connect(database) as connection:
                connection.executescript(
                    "PRAGMA foreign_keys=ON; CREATE TABLE nodes(id INTEGER PRIMARY KEY);"
                    "CREATE TABLE edges(node_id INTEGER REFERENCES nodes(id));"
                    "PRAGMA foreign_keys=OFF; INSERT INTO edges VALUES(999);"
                )
            return {"status": "rebuilt"}
        else:
            return real_build(_root, database, force=force)

    monkeypatch.setattr(refresh_job.index_builder, "build", adversarial_build)
    if failure_mode == "stale-claim":
        calls = 0
        original = repository.assert_claim_active

        def fenced(current: object) -> None:
            nonlocal calls
            calls += 1
            if calls > 1:
                raise ForgeJobConflictError("stale claim")
            original(current)

        monkeypatch.setattr(repository, "assert_claim_active", fenced)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)
    assert target.read_bytes() == b"prior-valid-database"
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "replacement",
    [
        "CREATE TABLE file_extractions (path TEXT PRIMARY KEY)",
        (
            "CREATE TABLE file_extractions (path BLOB PRIMARY KEY, source_digest TEXT NOT NULL, "
            "language TEXT NOT NULL, extraction_version TEXT NOT NULL, "
            "schema_version TEXT NOT NULL, tool_version TEXT NOT NULL, "
            "payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
            "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, "
            "payload_bytes INTEGER NOT NULL, "
            "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)"
        ),
        (
            "CREATE TABLE file_extractions (path TEXT PRIMARY KEY, source_digest TEXT, "
            "language TEXT NOT NULL, extraction_version TEXT NOT NULL, "
            "schema_version TEXT NOT NULL, tool_version TEXT NOT NULL, "
            "payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
            "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, "
            "payload_bytes INTEGER NOT NULL, "
            "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)"
        ),
        (
            "CREATE TABLE file_extractions (path TEXT NOT NULL, source_digest TEXT NOT NULL, "
            "language TEXT NOT NULL, extraction_version TEXT NOT NULL, "
            "schema_version TEXT NOT NULL, tool_version TEXT NOT NULL, "
            "payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
            "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, "
            "payload_bytes INTEGER NOT NULL, "
            "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)"
        ),
        (
            "CREATE TABLE file_extractions (path TEXT PRIMARY KEY, source_digest TEXT NOT NULL, "
            "language TEXT NOT NULL, extraction_version TEXT NOT NULL, "
            "schema_version TEXT NOT NULL, tool_version TEXT NOT NULL, "
            "payload_format TEXT NOT NULL, payload_version TEXT NOT NULL, "
            "payload BLOB NOT NULL, payload_digest TEXT NOT NULL, "
            "payload_bytes INTEGER NOT NULL, "
            "canonical_digest TEXT NOT NULL, canonical_bytes INTEGER NOT NULL)"
        ),
    ],
)
async def test_registered_refresh_handler_rejects_malformed_file_extractions_schema(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    replacement: str,
) -> None:
    """A staged extraction table must retain the cache reader's complete contract."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior_database = target.read_bytes()
    workspace = LocalWorkspace(root, root, cache, "workspace-malformed-extractions")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = "r" * 64
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-malformed")
    assert claim is not None
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(refresh_job, "desired_code_map_revision", lambda _root: revision)
    real_build = refresh_job.index_builder.build

    def adversarial_build(
        build_root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, object]:
        result = real_build(build_root, database, force=force, reuse_database=reuse_database)
        with sqlite3.connect(database) as connection:
            connection.executescript(f"DROP TABLE file_extractions;{replacement};")
            connection.commit()
        return result

    monkeypatch.setattr(refresh_job.index_builder, "build", adversarial_build)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] != "succeeded"
    assert target.read_bytes() == prior_database
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT path FROM file_extractions").fetchone() is not None
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_registered_refresh_handler_rejects_altered_canonical_index_ddl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior_database = target.read_bytes()
    workspace = LocalWorkspace(root, root, cache, "workspace-malformed-index")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = "r" * 64
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-malformed-index")
    assert claim is not None
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(refresh_job, "desired_code_map_revision", lambda _root: revision)
    real_build = refresh_job.index_builder.build

    def adversarial_build(
        build_root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, object]:
        result = real_build(build_root, database, force=force, reuse_database=reuse_database)
        with sqlite3.connect(database) as connection:
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")
            connection.commit()
        return result

    monkeypatch.setattr(refresh_job.index_builder, "build", adversarial_build)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] != "succeeded"
    assert target.read_bytes() == prior_database
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_refresh_handler_rechecks_source_revision_inside_fenced_publication_effect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source_path = "services/demo/owner.py"
    _write(root, source_path, "def before_publication() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior_database = target.read_bytes()
    workspace = LocalWorkspace(
        root=root, workspace_root=root, cache_dir=cache, workspace_id="workspace-revision-race"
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
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-revision-race")
    assert claim is not None and claim["job_id"] == queued["job_id"]
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    original_complete = repository.complete_with_fenced_effect

    def drift_after_prepublication_guard(
        active_claim: ClaimedJob,
        *,
        result_code: str,
        effect: Callable[[], None],
        rollback: Callable[[], None],
    ) -> None:
        _write(root, source_path, "def changed_before_effect() -> None: pass\n")
        original_complete(
            active_claim,
            result_code=result_code,
            effect=effect,
            rollback=rollback,
        )

    monkeypatch.setattr(repository, "complete_with_fenced_effect", drift_after_prepublication_guard)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "superseded"
    assert status["result_code"] == "newer_revision"
    assert target.read_bytes() == prior_database
    assert not index_builder.is_current(root, target)
    successor = repository.claim(workspace_id=workspace.workspace_id, owner="worker-successor")
    assert successor is not None
    assert successor["revision"] == refresh_job.desired_code_map_revision(root)
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("revoked_at", ["publication_guard", "physical_effect"])
async def test_refresh_handler_revalidates_local_write_contract_at_publication_fences(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    revoked_at: str,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    class ContractRevoked(Exception):
        pass

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def current() -> None: pass\n")
    target = cache / "code-map.sqlite"
    target.write_bytes(b"prior")
    workspace = LocalWorkspace(root, root, cache, "workspace-contract-race")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = refresh_job.desired_code_map_revision(root)
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-contract-race")
    assert claim is not None
    revoked = False

    def require_current_contract() -> None:
        if revoked:
            raise ContractRevoked()

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", require_current_contract)
    if revoked_at == "publication_guard":
        real_build = refresh_job.index_builder.build

        def revoke_after_build(
            build_root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
        ) -> dict[str, object]:
            nonlocal revoked
            result = real_build(build_root, database, force=force, reuse_database=reuse_database)
            revoked = True
            return result

        monkeypatch.setattr(refresh_job.index_builder, "build", revoke_after_build)
    else:
        complete = repository.complete_with_fenced_effect

        def revoke_before_effect(
            active_claim: ClaimedJob,
            *,
            result_code: str,
            effect: Callable[[], None],
            rollback: Callable[[], None],
        ) -> None:
            nonlocal revoked
            revoked = True
            complete(
                active_claim,
                result_code=result_code,
                effect=effect,
                rollback=rollback,
            )

        monkeypatch.setattr(repository, "complete_with_fenced_effect", revoke_before_effect)

    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] != "succeeded"
    assert target.read_bytes() == b"prior"
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_generic_refresh_without_inherited_local_contract_still_publishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    )
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    for name in (LOCAL_MCP_LEASE_ID_ENV, LOCAL_MCP_RUNTIME_STATE_ENV, LOCAL_MCP_WRITE_ENABLED_ENV):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    cache.chmod(0o700)
    _write(root, "services/demo/owner.py", "def current() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-generic-worker")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    revision = refresh_job.desired_code_map_revision(root)
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="generic-worker")
    assert claim is not None
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert index_builder.is_current(root, cache / "code-map.sqlite")


@pytest.mark.asyncio
async def test_refresh_handler_requeues_source_drift_detected_during_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def before_build() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior_database = target.read_bytes()
    workspace = LocalWorkspace(
        root=root, workspace_root=root, cache_dir=cache, workspace_id="build-drift"
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-build-drift")
    assert claim is not None and claim["job_id"] == queued["job_id"]
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(
        code_map_publication,
        "build_validate_and_publish_code_map",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            index_builder.CodeMapSourceChangedError("source drift")
        ),
    )
    _write(root, "services/demo/owner.py", "def after_build() -> None: pass\n")
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "superseded"
    assert target.read_bytes() == prior_database
    successor = repository.claim(workspace_id=workspace.workspace_id, owner="worker-successor")
    assert successor is not None
    assert successor["revision"] == refresh_job.desired_code_map_revision(root)


@pytest.mark.asyncio
@pytest.mark.parametrize("git_worktree", [False, True], ids=["fallback", "git"])
async def test_refresh_handler_rejects_aba_snapshot_corpus_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    git_worktree: bool,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source_path = "services/demo/owner.py"
    source_a = "def revision_a() -> None: pass\n"
    source_b = "def revision_b() -> None: pass\n"
    _write(root, source_path, source_a)
    if git_worktree:
        git = CanonicalGit.bind(root, monkeypatch)
        git.setup("add", source_path)
        git.setup("commit", "-m", "revision a")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior_database = target.read_bytes()
    workspace = LocalWorkspace(root, root, cache, "workspace-snapshot-aba")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    requested_revision = refresh_job.desired_code_map_revision(root)
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=requested_revision,
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-snapshot-aba")
    assert claim is not None and claim["job_id"] == queued["job_id"]
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    real_snapshot = index_build.source_snapshot

    @contextmanager
    def aba_snapshot(
        snapshot_root: Path,
        relative_paths: list[str],
        *,
        cache_dir: Path,
        max_files: int,
        max_file_bytes: int,
        max_total_bytes: int,
    ) -> Generator[SourceSnapshot]:
        _write(root, source_path, source_b)
        with real_snapshot(
            snapshot_root,
            relative_paths,
            cache_dir=cache_dir,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        ) as snapshot:
            _write(root, source_path, source_a)
            yield snapshot

    monkeypatch.setattr(index_build, "source_snapshot", aba_snapshot)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "superseded"
    assert status["result_code"] == "newer_revision"
    assert target.read_bytes() == prior_database
    successor = repository.claim(workspace_id=workspace.workspace_id, owner="worker-successor")
    assert successor is not None
    assert successor["revision"] == requested_revision
    assert list(cache.glob(".code-map.*.sqlite")) == []


def test_pre_v5_database_is_rejected_before_query_sql(tmp_path: Path) -> None:
    _write(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value = '4' WHERE key = 'schema_version'")
        connection.commit()

    _, state, diagnostic = code_map_currentness.stale_index_diagnostic(
        LocalWorkspace(tmp_path, tmp_path, database.parent, "pre-v5-diagnostic"),
        database,
        request=code_map_currentness.QueryRequest(),
    )

    assert state == "invalid", "pre-v5 database was exposed as queryable stale evidence"
    assert diagnostic["result_available"] is False
    assert diagnostic["reason"] == "incompatible_schema"


@pytest.mark.parametrize("mutation", ["edge_relations_view", "nodes_name_index"])
def test_metadata_matching_forged_schema_is_not_current_or_queryable(
    tmp_path: Path, mutation: str
) -> None:
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        if mutation == "edge_relations_view":
            connection.execute("DROP VIEW edge_relations")
            connection.execute(
                "CREATE VIEW edge_relations AS "
                "SELECT edges.id, src.id AS src, dst.id AS dst, edges.kind, edges.path, "
                "edges.line, edges.evidence, edges.confidence, edges.occurrence_count "
                "FROM edges JOIN nodes AS src ON src.node_id = edges.src_node_id "
                "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id WHERE 1 = 0"
            )
        else:
            connection.execute("DROP INDEX nodes_name")
            connection.execute("CREATE INDEX nodes_name ON nodes(qualname)")
        connection.commit()
        assert connection.execute(
            "SELECT value FROM metadata WHERE key = 'schema_version'"
        ).fetchone()

    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "forged-current-query")
    assert index_builder.is_current(tmp_path, database) is False
    response = query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh="never",
        enqueue_refresh=lambda *_args, **_kwargs: pytest.fail("forged database must not enqueue"),
    )

    assert response.index_state == "invalid"
    assert response.result_available is False
    assert response.result["refresh_required"] is True


def test_direct_query_rejects_schema_forged_after_initial_currentness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fail closed when Code Map DDL changes after freshness but before query execution."""
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "direct-query-toctou")
    real_index_current = code_map_currentness.index_current
    real_execute_query = query_runtime.execute_query
    currentness_checks = 0
    graph_query_calls = 0

    def forge_edge_relations_after_initial_currentness(
        checked_workspace: object, checked_database: Path
    ) -> bool:
        nonlocal currentness_checks
        currentness_checks += 1
        is_current = real_index_current(checked_workspace, checked_database)
        if currentness_checks == 1:
            assert is_current is True
            with sqlite3.connect(checked_database) as connection:
                connection.execute("DROP VIEW edge_relations")
                connection.execute(
                    "CREATE VIEW edge_relations AS "
                    "SELECT edges.id, src.id AS src, dst.id AS dst, edges.kind, edges.path, "
                    "edges.line, edges.evidence, edges.confidence, edges.occurrence_count "
                    "FROM edges JOIN nodes AS src ON src.node_id = edges.src_node_id "
                    "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id WHERE 1 = 0"
                )
                connection.commit()
                assert connection.execute(
                    "SELECT value FROM metadata WHERE key = 'schema_version'"
                ).fetchone()
        return is_current

    def record_graph_query(*args: object, **kwargs: object) -> object:
        nonlocal graph_query_calls
        graph_query_calls += 1
        return real_execute_query(*args, **kwargs)

    monkeypatch.setattr(
        code_map_currentness,
        "index_current",
        forge_edge_relations_after_initial_currentness,
    )
    monkeypatch.setattr(query_runtime, "execute_query", record_graph_query)

    response = query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh="never",
        enqueue_refresh=lambda *_args, **_kwargs: pytest.fail("invalid database must not enqueue"),
    )

    assert currentness_checks == 1
    assert graph_query_calls == 0
    assert response.index_state == "invalid"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "invalid",
        "refresh_required": True,
    }


def test_direct_query_verifies_one_snapshot_and_hides_source_changed_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One request verifies one SQLite snapshot and never publishes after source drift."""
    from contextunity.forge.workspace.code_map import index_inventory

    source = "services/demo/worker.py"
    _write(tmp_path, source, "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "single-snapshot-query")
    real_inventory_check = index_inventory.persisted_inventory_metadata_valid
    real_execute_query = query_runtime.execute_query
    inventory_checks = 0

    def count_inventory_checks(*args: object, **kwargs: object) -> bool:
        nonlocal inventory_checks
        inventory_checks += 1
        return real_inventory_check(*args, **kwargs)

    def change_source_after_query(*args: object, **kwargs: object) -> object:
        result = real_execute_query(*args, **kwargs)
        _write(tmp_path, source, "def changed() -> None: pass\n")
        return result

    monkeypatch.setattr(
        index_inventory,
        "persisted_inventory_metadata_valid",
        count_inventory_checks,
    )
    monkeypatch.setattr(query_runtime, "execute_query", change_source_after_query)

    response = query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh="never",
        enqueue_refresh=lambda *_args, **_kwargs: pytest.fail("source drift must not enqueue"),
    )

    assert inventory_checks == 2
    assert response.index_state == "stale"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "source_changed",
        "refresh_required": True,
    }


def test_query_rejects_certificate_after_verification_before_its_final_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source revision newer than an active certificate cannot bypass snapshot validation."""
    source = "services/demo/worker.py"
    _write(tmp_path, source, "def target() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(tmp_path, tmp_path, database.parent, "certificate-source-race")
    certificate = asyncio.run(code_map_verification.verify(workspace))
    _write(tmp_path, source, "def changed() -> None: pass\n")

    monkeypatch.setattr(code_map_verification, "active_generation", lambda _workspace: certificate)
    monkeypatch.setattr(
        query_runtime,
        "execute_query",
        lambda *_args, **_kwargs: pytest.fail("mismatched certificate must not execute a query"),
    )

    response = query_runtime.query_code_map(
        workspace,
        operation="overview",
        selector=None,
        selector_to=None,
        depth=None,
        limit=10,
        direction=None,
        view=None,
        profile=None,
        with_rationale=None,
        refresh="never",
        enqueue_refresh=lambda *_args, **_kwargs: pytest.fail("refresh must not enqueue"),
    )

    assert response.index_state == "stale"
    assert response.result_available is False
    assert response.result == {
        "status": "stale",
        "database_state": "stale",
        "refresh_required": True,
    }


def test_discovery_contract_exists_at_facade_and_backend(tmp_path: Path) -> None:
    facade = inspect.signature(workspace_service.code_map_query)
    expected = {
        "query_text",
        "match_mode",
        "component",
        "path_prefix",
        "source_class",
        "cursor",
        "limit",
    }
    assert expected <= set(facade.parameters), "discover facade schema is incomplete"
    discover = getattr(index_queries, "discover", None)
    assert callable(discover), "discover backend is missing"

    _write(
        tmp_path,
        "services/demo/lifecycle.py",
        """
        def lifecycle_schema_preflight() -> None:
            return None

        def lifecycle_schema_preflight_worker() -> None:
            return None
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_lifecycle.py",
        "def test_lifecycle_schema_preflight() -> None: pass\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        first = discover(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=1,
        )
        assert first["page_state"] == "results"
        assert first["corpus_status"] in {"complete", "incomplete"}
        assert len(first["candidates"]) == 1
        assert first["candidates"][0]["source_class"] == "production"
        assert first["candidates"][0]["match_reasons"]
        assert first["next_cursor"]
        assert first == discover(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=1,
        )
        for changed_filter in (
            {"match_mode": "any"},
            {"component": "services/other"},
            {"path_prefix": "services/other"},
            {"source_class": "any"},
        ):
            arguments = {
                "query_text": "lifecycle schema preflight",
                "match_mode": "all",
                "component": "services/demo",
                "path_prefix": "services/demo",
                "source_class": "production",
                "cursor": first["next_cursor"],
                "limit": 1,
            }
            arguments.update(changed_filter)
            with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
                discover(connection, **arguments)
        fingerprint = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()[0]
        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", ("0" * 64,))
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover(
                connection,
                query_text="lifecycle schema preflight",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first["next_cursor"],
                limit=1,
            )

        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", (fingerprint,))
        schema_version = connection.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        ).fetchone()[0]
        connection.execute("UPDATE metadata SET value='999' WHERE key='schema_version'")
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover(
                connection,
                query_text="lifecycle schema preflight",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first["next_cursor"],
                limit=1,
            )
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='schema_version'", (schema_version,)
        )
        second = discover(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=first["next_cursor"],
            limit=1,
        )
        assert second["candidates"] != first["candidates"]
        assert second["truncated"] is False
        assert second["next_cursor"] is None
        empty = discover(
            connection,
            query_text="term-that-does-not-exist",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="any",
            cursor=None,
            limit=10,
        )
        assert empty["page_state"] == "empty"
        assert empty["candidates"] == []
        any_terms = discover(
            connection,
            query_text="lifecycle absentterm",
            match_mode="any",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
        all_terms = discover(
            connection,
            query_text="lifecycle absentterm",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
        assert any_terms["total"] > 0
        assert all_terms["page_state"] == "empty"
        assert all(
            item["path"].startswith("services/demo/") and item["source_class"] == "production"
            for item in any_terms["candidates"]
        )
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover(
                connection,
                query_text="different query",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first["next_cursor"],
                limit=1,
            )


def test_discovery_terms_are_deduplicated_and_have_a_closed_capacity(tmp_path: Path) -> None:
    assert index_queries._discovery_terms("Owner_owner OWNER ownerPath") == ["owner", "path"]
    _write(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    query_text = " ".join(f"term{index}" for index in range(index_queries.MAX_DISCOVERY_TERMS + 1))

    with sqlite3.connect(database) as connection:
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="too many terms"):
            index_queries.discover(
                connection,
                query_text=query_text,
                match_mode="all",
                component=None,
                path_prefix=None,
                source_class="any",
                cursor=None,
                limit=1,
            )


def test_discovery_deep_path_cursor_stays_publicly_bounded_and_pages(tmp_path: Path) -> None:
    deep_directory = "/".join("nested" + str(index) + "x" * 100 for index in range(20))
    for suffix in ("first", "second"):
        _write(
            tmp_path,
            f"services/demo/{deep_directory}/{suffix}.py",
            f"def deep_cursor_owner_{suffix}() -> None: pass\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        first = index_queries.discover(
            connection,
            query_text="deep cursor owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
        assert isinstance(first["next_cursor"], str)
        assert len(first["next_cursor"]) <= 2048
        second = index_queries.discover(
            connection,
            query_text="deep cursor owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=first["next_cursor"],
            limit=1,
        )

    assert first["candidates"] != second["candidates"]
    assert second["page_state"] == "results"


def test_discovery_cursor_accepts_equivalent_normalized_query(tmp_path: Path) -> None:
    _write(tmp_path, "services/demo/a.py", "def foo_bar_related() -> None: pass\n")
    _write(tmp_path, "services/demo/z.py", "def foo_bar() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    arguments = {
        "match_mode": "all",
        "component": "services/demo",
        "path_prefix": None,
        "source_class": "production",
        "limit": 1,
    }
    with sqlite3.connect(database) as connection:
        snake_first = index_queries.discover(
            connection, query_text="foo_bar", cursor=None, **arguments
        )
        normalized_first = index_queries.discover(
            connection, query_text="foo bar", cursor=None, **arguments
        )
        snake_continuation = index_queries.discover(
            connection,
            query_text="foo bar",
            cursor=snake_first["next_cursor"],
            **arguments,
        )
        normalized_continuation = index_queries.discover(
            connection,
            query_text="foo bar",
            cursor=normalized_first["next_cursor"],
            **arguments,
        )

    assert snake_first["candidates"] == normalized_first["candidates"]
    assert snake_continuation["candidates"] == normalized_continuation["candidates"]
    assert [item["path"] for item in snake_first["candidates"]] == ["services/demo/a.py"]
    assert [item["path"] for item in snake_continuation["candidates"]] == ["services/demo/z.py"]


@pytest.mark.parametrize(
    ("position", "invalid"),
    [
        (0, None),
        (0, True),
        (1, 2),
        (2, 4),
        (3, {}),
        (3, ""),
        (4, 0),
        (5, []),
        (5, ""),
    ],
)
def test_discovery_cursor_rejects_every_invalid_order_field_type(
    position: int,
    invalid: object,
) -> None:
    order: list[object] = [1, 0, 2, "services/demo.py", 7, "function:demo"]
    order[position] = invalid
    cursor = index_queries.encode_discovery_cursor(
        {
            "index_fingerprint": "a" * 64,
            "schema_version": "5",
            "filter_digest": "b" * 64,
            "last_order_tuple": order,
        }
    )
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
        index_queries.decode_discovery_cursor(cursor)


@pytest.mark.parametrize(
    "mutation",
    [
        {"index_fingerprint": "A" * 64},
        {"index_fingerprint": "a" * 63},
        {"schema_version": 5},
        {"schema_version": ""},
        {"filter_digest": "z" * 64},
        {"extra": "field"},
    ],
)
def test_discovery_cursor_rejects_invalid_envelope(mutation: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "index_fingerprint": "a" * 64,
        "schema_version": "5",
        "filter_digest": "b" * 64,
        "last_order_tuple": [1, 0, 2, "services/demo.py", 7, "function:demo"],
    }
    payload.update(mutation)
    cursor = index_queries.encode_discovery_cursor(payload)
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
        index_queries.decode_discovery_cursor(cursor)


@pytest.mark.parametrize("value", ["services\\demo", "services//demo", "services/./demo"])
def test_discovery_rejects_noncanonical_repository_prefix(value: str) -> None:
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="component"):
        index_queries._validate_discovery_path(value, field="component", maximum=256)


@pytest.mark.parametrize("literal", ["percent%", "under_score"])
def test_discovery_path_filters_are_literal_not_sql_patterns(
    tmp_path: Path,
    literal: str,
) -> None:
    sibling = "percentX" if literal == "percent%" else "underXscore"
    for component in (literal, sibling):
        _write(
            tmp_path,
            f"services/{component}/owner.py",
            "def shared_literal_owner() -> None: pass\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        for field in ("component", "path_prefix"):
            arguments = {
                "query_text": "shared literal owner",
                "match_mode": "all",
                "component": None,
                "path_prefix": None,
                "source_class": "production",
                "cursor": None,
                "limit": 10,
            }
            arguments[field] = f"services/{literal}"
            result = index_queries.discover(connection, **arguments)
            assert {item["path"] for item in result["candidates"]} == {
                f"services/{literal}/owner.py"
            }


@pytest.mark.parametrize(
    ("query_text", "production_path", "production_symbol"),
    [
        (
            "PostgreSQL lifecycle schema preflight content hash RLS",
            "services/brain/src/lifecycle_schema.py",
            "postgresql_lifecycle_schema_preflight_content_hash_rls",
        ),
        (
            "documentation delete empty source jobs",
            "services/forge/src/documentation_jobs.py",
            "documentation_delete_empty_source_jobs",
        ),
        (
            "worker credential isolation brain token",
            "services/worker/src/credential_isolation.py",
            "worker_credential_isolation_brain_token",
        ),
    ],
)
def test_discovery_issue_prose_has_closed_reasons_and_frozen_total_order(
    tmp_path: Path,
    query_text: str,
    production_path: str,
    production_symbol: str,
) -> None:
    discover = getattr(index_queries, "discover", None)
    assert callable(discover), "discover backend is missing"
    _write(tmp_path, production_path, f"def {production_symbol}() -> None: pass\n")
    _write(
        tmp_path,
        f"tests/test_{Path(production_path).stem}.py",
        f"def test_{production_symbol}() -> None: pass\n",
    )
    _write(
        tmp_path,
        "shared/generic.py",
        "def lifecycle_documentation_worker_brain() -> None: pass\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        result = discover(
            connection,
            query_text=query_text,
            match_mode="any",
            component=None,
            path_prefix=None,
            source_class=None,
            cursor=None,
            limit=20,
        )

    allowed_reasons = {
        "exact_identifier",
        "qualified_identifier",
        "all_terms",
        "partial_terms",
        "path_term",
        "production_class",
        "test_class",
    }
    candidates = result["candidates"]
    assert candidates and candidates[0]["path"] == production_path
    assert "all_terms" in candidates[0]["match_reasons"]
    assert "production_class" in candidates[0]["match_reasons"]
    assert all(
        set(candidate["match_reasons"]) <= allowed_reasons and len(candidate["match_reasons"]) <= 8
        for candidate in candidates
    )

    def frozen_order(candidate: dict[str, object]) -> tuple[object, ...]:
        reasons = set(candidate["match_reasons"])
        production_rank = 0 if candidate["source_class"] == "production" else 1
        exactness_rank = (
            0
            if "exact_identifier" in reasons
            else 1
            if "qualified_identifier" in reasons
            else 2
            if "all_terms" in reasons
            else 3
        )
        return (
            candidate["bm25_score_micros"],
            production_rank,
            exactness_rank,
            candidate["path"],
            candidate["line"],
            candidate["public_node_id"],
        )

    assert candidates == sorted(candidates, key=frozen_order)


@pytest.mark.parametrize(
    ("override", "value"),
    [
        ("query_text", ""),
        ("query_text", "x" * 513),
        ("component", ""),
        ("component", "x" * 257),
        ("path_prefix", ""),
        ("path_prefix", "x" * 513),
        ("cursor", "x" * 2049),
        ("limit", 0),
        ("limit", 101),
        ("match_mode", "xor"),
        ("source_class", "generated"),
        ("path_prefix", "/absolute/path"),
        ("path_prefix", "services/../escape"),
    ],
    ids=[
        "query-empty",
        "query-over-max",
        "component-empty",
        "component-over-max",
        "path-empty",
        "path-over-max",
        "cursor-over-max",
        "limit-below-min",
        "limit-over-max",
        "match-mode-invalid",
        "source-class-invalid",
        "path-absolute",
        "path-escape",
    ],
)
def test_discovery_backend_rejects_every_out_of_bound_field(
    override: str,
    value: object,
) -> None:
    discover = getattr(index_queries, "discover", None)
    assert callable(discover), "discover backend is missing"
    arguments: dict[str, object] = {
        "query_text": "valid query",
        "match_mode": "all",
        "component": "services/demo",
        "path_prefix": "services/demo",
        "source_class": "production",
        "cursor": None,
        "limit": 10,
    }
    arguments[override] = value
    with sqlite3.connect(":memory:") as connection:
        with pytest.raises(LocalEvidenceInvalidArgumentError):
            discover(connection, **arguments)


def test_discovery_budget_prunes_only_complete_candidate_tails() -> None:
    from contextunity.forge.workspace.code_map_response import budget_code_map_result
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError

    candidates = [
        {
            "public_node_id": f"symbol:{index}",
            "kind": "function",
            "name": f"huge_{index}",
            "line": index + 1,
            "source_class": "production",
            "bm25_score_micros": index,
            "match_reasons": ["all_terms"],
            "selector": "function:" + "x" * 500,
            "qualname": "demo." + "q" * 500,
            "path": "services/demo/" + "p" * 480 + ".py",
        }
        for index in range(100)
    ]
    with pytest.raises(LocalEvidenceInvariantError, match="continuation cursor"):
        budget_code_map_result(
            {
                "candidates": json.loads(json.dumps(candidates)),
                "total": 100,
                "page_state": "results",
                "next_cursor": "malformed",
                "truncated": False,
                "index_fingerprint": "f" * 64,
                "corpus_status": "complete",
                "incomplete_reasons": [],
            },
            item_limit=100,
        )
    result = budget_code_map_result(
        {
            "candidates": candidates,
            "total": 100,
            "page_state": "results",
            "next_cursor": index_queries.encode_discovery_cursor(
                {
                    "index_fingerprint": "f" * 64,
                    "schema_version": "5",
                    "filter_digest": "e" * 64,
                    "last_order_tuple": [99, 0, 2, "services/demo/99.py", 100, "symbol:99"],
                }
            ),
            "truncated": False,
            "index_fingerprint": "f" * 64,
            "corpus_status": "complete",
            "incomplete_reasons": [],
        },
        item_limit=100,
    )

    assert result["truncated"] is True
    assert result["corpus_status"] == "complete"
    assert result["incomplete_reasons"] == []
    assert result["next_cursor"] != "cursor-99"
    candidate_fields = {
        "public_node_id",
        "selector",
        "kind",
        "name",
        "qualname",
        "path",
        "line",
        "source_class",
        "bm25_score_micros",
        "match_reasons",
    }
    assert all(set(candidate) == candidate_fields for candidate in result["candidates"])
    decode = getattr(index_queries, "decode_discovery_cursor", None)
    assert callable(decode), "cursor decoder is missing"
    decoded = decode(result["next_cursor"])
    last = result["candidates"][-1]
    assert tuple(decoded["last_order_tuple"]) == (
        last["bm25_score_micros"],
        0,
        2,
        last["path"],
        last["line"],
        last["public_node_id"],
    )
    assert decoded["index_fingerprint"] == result["index_fingerprint"]


def test_discovery_budget_can_page_a_large_terminal_backend_page() -> None:
    from contextunity.forge.workspace.code_map_response import budget_code_map_result

    cursor = index_queries.encode_discovery_cursor(
        {
            "index_fingerprint": "f" * 64,
            "schema_version": "5",
            "filter_digest": "e" * 64,
            "last_order_tuple": [99, 0, 2, "services/demo/99.py", 100, "symbol:99"],
        }
    )
    candidates = [
        {
            "public_node_id": f"symbol:{index}",
            "selector": "function:" + "x" * 500,
            "kind": "function",
            "name": f"huge_{index}",
            "qualname": "demo." + "q" * 500,
            "path": "services/demo/" + "p" * 480 + f"_{index}.py",
            "line": index + 1,
            "source_class": "production",
            "bm25_score_micros": index,
            "match_reasons": ["all_terms"],
        }
        for index in range(100)
    ]
    result = budget_code_map_result(
        {
            "candidates": candidates,
            "total": 100,
            "page_state": "results",
            "next_cursor": None,
            "truncated": False,
            "index_fingerprint": "f" * 64,
            "corpus_status": "complete",
            "incomplete_reasons": [],
            "_continuation_cursor": cursor,
        },
        item_limit=100,
    )
    assert result["truncated"] is True
    assert isinstance(result["next_cursor"], str)
    assert "_continuation_cursor" not in result


def test_runtime_profile_excludes_structural_and_test_edges_from_traversal_and_degree(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "services/demo/runtime.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import target

        def test_target() -> None:
            target()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        runtime = index_queries.neighbors(
            connection,
            "function:target",
            direction="both",
            depth=2,
            limit=20,
            profile="runtime",
        )

    edge_kinds = {str(edge["kind"]) for edge in runtime["edges"]}
    assert edge_kinds <= {"calls", "calls_rpc", "handles", "imports", "references"}
    assert not edge_kinds & {"contains", "defines", "owns", "tests"}
    assert runtime["hub_degree"] == len(runtime["edges"])


def test_clean_current_checkout_code_map_stays_within_storage_budget(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    repository = Path(__file__).resolve().parents[3]
    database = tmp_path / "current-checkout-code-map.sqlite"
    index_builder.build(repository, database, force=True)
    with sqlite3.connect(database) as connection:
        logical_relations = int(connection.execute("SELECT count(*) FROM edges").fetchone()[0])
        raw_occurrences = int(
            connection.execute("SELECT coalesce(sum(occurrence_count), 0) FROM edges").fetchone()[0]
        )
        edge_classes = {
            str(kind): int(count)
            for kind, count in connection.execute(
                "SELECT kind, count(*) FROM edges GROUP BY kind ORDER BY kind"
            )
        }
    report = {
        "logical_relations": logical_relations,
        "raw_occurrences": raw_occurrences,
        "edge_classes": edge_classes,
        "database_bytes": database.stat().st_size,
    }

    assert report["database_bytes"] <= index_cache.MAX_DATABASE_BYTES, report
    assert report["raw_occurrences"] >= report["logical_relations"]


def test_qualified_relations_are_typed_and_not_guessed(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/base.py",
        """
        class HandlerMixin:
            def handle(self) -> None:
                return None
        """,
    )
    _write(
        tmp_path,
        "services/demo/worker.py",
        """
        from .base import HandlerMixin

        class Worker(HandlerMixin):
            pass

        callback = Worker.handle
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        relations = {
            (str(row["src_name"]), str(row["dst_name"]), str(row["kind"]))
            for row in connection.execute(
                "SELECT src.name AS src_name, dst.name AS dst_name, edges.kind AS kind "
                "FROM edges JOIN nodes AS src ON src.node_id=edges.src_node_id "
                "JOIN nodes AS dst ON dst.node_id=edges.dst_node_id"
            )
        }

    assert any(dst == "HandlerMixin" and kind == "imports" for _, dst, kind in relations)
    assert ("Worker", "HandlerMixin", "inherits") in relations
    assert any(dst == "handle" and kind == "references" for _, dst, kind in relations)


def test_wrapper_callable_resolves_but_ambiguous_dynamic_target_stays_unresolved(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "services/demo/alpha.py", "def execute() -> None: pass\n")
    _write(tmp_path, "services/demo/beta.py", "def execute() -> None: pass\n")
    _write(
        tmp_path,
        "services/demo/wrapper.py",
        """
        from .alpha import execute as alpha_execute

        def invoke(callback):
            return callback()

        invoke(alpha_execute)

        def dynamic(dispatch, name):
            return getattr(dispatch, name)()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        typed = connection.execute(
            "SELECT dst.qualname, edges.kind FROM edges "
            "JOIN nodes AS dst ON dst.node_id=edges.dst_node_id "
            "WHERE edges.path='services/demo/wrapper.py' AND dst.qualname LIKE '%alpha.execute'"
        ).fetchall()
        guessed = connection.execute(
            "SELECT dst.qualname FROM edges "
            "JOIN nodes AS dst ON dst.node_id=edges.dst_node_id "
            "WHERE edges.path='services/demo/wrapper.py' AND dst.name='execute' "
            "AND edges.evidence LIKE '%getattr%'"
        ).fetchall()
        unresolved = connection.execute(
            "SELECT status, evidence FROM resolution_coverage "
            "WHERE path='services/demo/wrapper.py' AND expression='getattr(dispatch, name)'"
        ).fetchone()
    assert any(kind in {"references", "calls"} for _, kind in typed)
    assert guessed == []
    assert unresolved is not None and tuple(unresolved) == ("unresolved", "dynamic_target")


def test_live_owner_issue_queries_and_closed_incomplete_reasons(tmp_path: Path) -> None:
    repository = Path(__file__).resolve().parents[3]
    owners = [
        (
            "PostgreSQL lifecycle schema preflight content hash RLS",
            "services/brain/migrations/versions/0009_cp1_storage_reset.py",
            "_reject_parallel_cell_edge_tables",
        ),
        (
            "documentation delete empty source jobs",
            "services/forge/src/contextunity/forge/documentation/execution.py",
            "delete_source",
        ),
        (
            "worker credential isolation brain token",
            "services/worker/src/contextunity/worker/core/brain_token.py",
            "create_brain_client",
        ),
    ]
    for _, relative, _ in owners:
        _write(tmp_path, relative, (repository / relative).read_text(encoding="utf-8"))
    _write(tmp_path, "services/demo/broken.py", "def broken(:\n")
    _write(
        tmp_path,
        "services/demo/generated/client.py",
        "# Generated by protoc\ndef generated_client(): pass\n",
    )
    _write(tmp_path, "services/demo/node_modules/pruned.py", "def pruned(): pass\n")
    _write(tmp_path, "services/demo/package-lock.yaml", "lockfileVersion: 3\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    discover = getattr(index_queries, "discover", None)
    assert callable(discover), "discover backend is missing"
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        for query_text, owner_path, owner_name in owners:
            result = discover(
                connection,
                query_text=query_text,
                match_mode="any",
                component=None,
                path_prefix=None,
                source_class="production",
                cursor=None,
                limit=20,
            )
            candidate = next(item for item in result["candidates"] if item["name"] == owner_name)
            assert candidate["path"] == owner_path
        assert set(result["incomplete_reasons"]) == {
            "excluded_files",
            "pruned_directories",
            "parse_errors",
            "generated_excluded",
        }
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    response_model = getattr(contracts, "CodeMapDiscoveryResponse")
    with pytest.raises(ValidationError):
        response_model.model_validate({**result, "incomplete_reasons": ["unknown_reason"]})


def test_duplicate_service_rpc_and_unowned_diff_paths_remain_distinct(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/core/protos/demo.proto",
        """
        syntax = "proto3";
        service AlphaService { rpc Fetch(Request) returns (Response); }
        service BetaService { rpc Fetch(Request) returns (Response); }
        message Request {}
        message Response {}
        """,
    )
    _write(
        tmp_path,
        "services/demo/client.py",
        """
        def load(alpha_stub, beta_stub, request):
            alpha_stub.Fetch(request)
            beta_stub.Fetch(request)
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        rpc_nodes = {
            str(row["qualname"])
            for row in connection.execute(
                "SELECT qualname FROM nodes WHERE kind='rpc' AND name='Fetch'"
            )
        }
        rpc_calls = {
            (str(row["receiver"]), str(row["target"]))
            for row in connection.execute(
                "SELECT edges.evidence AS receiver, dst.qualname AS target "
                "FROM edges JOIN nodes AS dst ON dst.node_id=edges.dst_node_id "
                "WHERE edges.kind='calls_rpc' AND edges.path='services/demo/client.py'"
            )
        }
        diff = index_queries.diff_impact(
            connection,
            ["services/demo/client.py", "unowned/new-file.py"],
            limit=10,
            profile="release",
        )

    assert rpc_nodes == {"AlphaService.Fetch", "BetaService.Fetch"}
    assert rpc_calls == {
        ("alpha_stub.Fetch", "AlphaService.Fetch"),
        ("beta_stub.Fetch", "BetaService.Fetch"),
    }
    assert [item["path"] for item in diff["changes"]] == [
        "services/demo/client.py",
        "unowned/new-file.py",
    ]
    assert diff["changed_path_count"] == 2
    assert diff["changes"][1]["resolution"]["status"] == "unresolved"


@pytest.mark.asyncio
async def test_stdio_generated_schemas_publish_all_bounds_and_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import contracts

    def fake_query(_workspace: object, **kwargs: object) -> object:
        assert kwargs["operation"] == "discover"
        return contracts.CodeMapQueryResult(
            workspace_id="workspace-red",
            index_fingerprint="f" * 64,
            refreshed=False,
            operation="discover",
            result={
                "candidates": [],
                "total": 0,
                "page_state": "empty",
                "next_cursor": None,
                "truncated": False,
                "index_fingerprint": "f" * 64,
                "corpus_status": "complete",
                "incomplete_reasons": [],
            },
        )

    monkeypatch.setattr(code_map_service, "_workspace", lambda: object())
    monkeypatch.setattr(code_map_service, "query_code_map", fake_query)
    mcp = FastMCP("cu488-red")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    assert "code_map_prove_removal" in tools
    discover_schema = tools["code_map_query"].inputSchema["properties"]
    assert discover_schema["selector"]["maxLength"] == 512
    assert discover_schema["selector_to"]["maxLength"] == 512
    assert discover_schema["query_text"]["minLength"] == 1
    assert discover_schema["query_text"]["maxLength"] == 512
    assert discover_schema["component"]["maxLength"] == 256
    assert discover_schema["path_prefix"]["maxLength"] == 512
    assert discover_schema["cursor"]["maxLength"] == 2048
    assert discover_schema["limit"]["minimum"] == 1
    assert discover_schema["limit"]["maximum"] == 100
    for name in ("code_map_explain", "code_map_inspect", "code_map_impact"):
        assert tools[name].inputSchema["properties"]["selector"]["maxLength"] == 512
    assert tools["code_map_inspect"].inputSchema["properties"]["context_lines"]["maximum"] == 32
    removal_schema = tools["code_map_prove_removal"].inputSchema["properties"]
    assert removal_schema["baseline_revision"]["pattern"] == "^[0-9a-f]{40}$"
    assert removal_schema["corpus_paths"]["minItems"] == 1
    assert removal_schema["corpus_paths"]["maxItems"] == 32
    assert removal_schema["forbidden"]["minItems"] == 1
    assert removal_schema["forbidden"]["maxItems"] == 64

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {
                "operation": "discover",
                "query_text": "lifecycle schema preflight",
                "match_mode": "all",
                "component": "services/demo",
                "path_prefix": "services/demo",
                "source_class": "production",
                "cursor": None,
                "limit": 10,
                "refresh": "never",
            },
        )
    assert called.structured_content is not None
    envelope = called.structured_content["result"]
    assert envelope["operation"] == "discover"
    assert envelope["result"]["page_state"] == "empty"
    assert envelope["result"]["corpus_status"] == "complete"


@pytest.mark.asyncio
async def test_real_fastmcp_removal_schema_is_discriminated_and_descriptive() -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("cu488-removal-schema")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    forbidden_schema = tools["code_map_prove_removal"].inputSchema["properties"]["forbidden"]
    assert forbidden_schema["examples"] == [
        {
            "kind": "module_path",
            "value": "contextunity.forge.legacy.module",
            "replacement": "contextunity.forge.workspace.removal_proof",
        }
    ]
    variants = forbidden_schema["items"]["oneOf"]
    assert {variant["properties"]["kind"]["const"] for variant in variants} == {
        "module_path",
        "symbol",
        "import",
        "entrypoint",
        "config",
    }
    for variant in variants:
        assert variant["required"] == ["kind", "value", "replacement"]
        assert variant["properties"]["value"]["pattern"].startswith("^")
        assert variant["properties"]["replacement"]["pattern"].startswith("^")
        assert variant["properties"]["replacement"]["examples"]
    module_path_variant = next(
        variant for variant in variants if variant["properties"]["kind"]["const"] == "module_path"
    )
    assert module_path_variant["properties"]["value"]["not"] == {"pattern": r"\.py$"}
    assert module_path_variant["properties"]["replacement"]["not"] == {"pattern": r"\.py$"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("code_map_query", {"operation": "query", "selector": "x" * 513}),
        (
            "code_map_query",
            {"operation": "path", "selector": "function:source", "selector_to": "x" * 513},
        ),
        ("code_map_explain", {"selector": "x" * 513}),
        ("code_map_inspect", {"selector": "x" * 513}),
        ("code_map_impact", {"selector": "x" * 513}),
    ],
)
async def test_real_fastmcp_rejects_overlong_code_map_selectors_before_workspace_resolution(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    arguments: dict[str, str],
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    def unexpected_workspace_resolution() -> object:
        pytest.fail("selector validation must run before workspace resolution")

    monkeypatch.setattr(code_map_service, "_workspace", unexpected_workspace_resolution)
    mcp = FastMCP("cu488-selector-bounds")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool(tool_name, arguments)


@pytest.mark.asyncio
async def test_real_discovery_backend_serializes_closed_response_through_mcp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(tmp_path, "services/demo/owner.py", "def lifecycle_schema_preflight() -> None: pass\n")
    cache = tmp_path / ".cache"
    database = cache / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(
        root=tmp_path, workspace_root=tmp_path, cache_dir=cache, workspace_id="workspace-real"
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("cu488-real")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {
                "operation": "discover",
                "query_text": "lifecycle schema preflight",
                "match_mode": "all",
                "component": "services/demo",
                "path_prefix": "services/demo",
                "source_class": "production",
                "cursor": None,
                "limit": 10,
                "refresh": "never",
            },
        )
    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert set(result) == {
        "candidates",
        "total",
        "page_state",
        "next_cursor",
        "truncated",
        "index_fingerprint",
        "corpus_status",
        "incomplete_reasons",
    }
    assert result["candidates"]
    assert set(result["candidates"][0]) == {
        "public_node_id",
        "selector",
        "kind",
        "name",
        "qualname",
        "path",
        "line",
        "source_class",
        "bm25_score_micros",
        "match_reasons",
    }


@pytest.mark.asyncio
async def test_real_mcp_explain_propagates_runtime_profile_to_composed_queries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(
        tmp_path,
        "services/demo/runtime.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import target

        def test_target() -> None:
            target()
        """,
    )
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-explain-profile",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("cu488-explain-profile")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {
                "operation": "explain",
                "selector": "function:target",
                "depth": 2,
                "profile": "runtime",
                "refresh": "never",
            },
        )

    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert result["impact"]["analysis"]["profile"] == "runtime"
    assert set(result["neighbors"]["edge_kinds"]) <= {
        "calls",
        "calls_rpc",
        "handles",
        "imports",
        "references",
    }
    assert result["slice"]["group_counts"]["tests"] == 0


@pytest.mark.asyncio
async def test_inspect_returns_digest_verified_bounded_source_and_direct_tests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(
        tmp_path,
        "services/demo/runtime.py",
        """
        def marker(function):
            return function

        @marker
        def target(value: int) -> int:
            def increment(inner: int) -> int:
                return inner + 1

            return increment(value)

        def caller() -> int:
            return target(1)
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import caller, target

        def test_target() -> None:
            assert target(1) == 2

        def test_caller() -> None:
            assert caller() == 2
        """,
    )
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-inspect",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("inspect-symbol")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_inspect",
            {
                "selector": "function:target",
                "context_lines": 1,
                "refresh": "never",
            },
        )

    assert called.structured_content is not None
    result = called.structured_content["result"]["result"]
    assert result["symbol"]["qualname"].endswith(".target")
    assert result["source"]["content"].lstrip().startswith("@marker")
    assert "def target(value: int) -> int:" in result["source"]["content"]
    assert "def increment(inner: int) -> int:" in result["source"]["content"]
    assert "def caller" not in result["source"]["content"]
    assert len(result["source"]["digest"]) == 64
    assert [item["name"] for item in result["tests"]] == ["test_target"]
    assert [item["test"]["name"] for item in result["indirect_tests"]] == ["test_caller"]
    assert result["indirect_test_count"] == 1
    assert result["indirect_tests_truncated"] is False
    assert result["indirect_tests"][0]["hops"] == 2
    assert all("id" not in node for node in result["indirect_tests"][0]["path"])
    assert [edge["kind"] for edge in result["indirect_tests"][0]["edges"]] == [
        "tests",
        "calls",
    ]
    assert not ({"contains", "defines", "owns"} & {item["kind"] for item in result["incoming"]})
    assert not ({"contains", "defines", "owns"} & {item["kind"] for item in result["outgoing"]})
    assert any(item["evidence"].endswith(".target") for item in result["incoming"])


@pytest.mark.asyncio
@pytest.mark.parametrize(("limit", "truncated"), ((1, True), (80, False)))
async def test_real_fastmcp_doctor_honors_caller_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
    truncated: bool,
) -> None:
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(
        tmp_path,
        "packages/demo/protos/diagnostics.proto",
        """
        syntax = "proto3";
        package demo;

        service Diagnostics {
          rpc First (Request) returns (Reply);
          rpc Second (Request) returns (Reply);
        }

        message Request {}
        message Reply {}
        """,
    )
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-doctor-limit",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("doctor-limit")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        called = await client.call_tool(
            "code_map_query",
            {"operation": "doctor", "limit": limit, "refresh": "never"},
        )

    assert called.structured_content is not None
    response = called.structured_content["result"]
    assert response["status"] == "ready"
    result = response["result"]
    assert len(result["rpc_classifications"]) <= limit
    assert result["truncated"] is truncated
    if limit == 1:
        assert result["diagnostic_counts"]["rpc_classifications"] == 2
        assert result["omitted_diagnostics"] == {"rpc_classifications": 1}
    else:
        assert len(result["rpc_classifications"]) == 2


def test_inspect_compacts_and_counts_many_indirect_test_paths(tmp_path: Path) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map import index_queries

    wrappers = "\n\n".join(
        f"def wrapper_{index}() -> int:\n    return target({index})" for index in range(12)
    )
    tests = "\n\n".join(
        f"def test_wrapper_{index}() -> None:\n    assert wrapper_{index}() == {index + 1}"
        for index in range(12)
    )
    imports = ", ".join(f"wrapper_{index}" for index in range(12))
    _write(
        tmp_path,
        "services/demo/runtime.py",
        f"def target(value: int) -> int:\n    return value + 1\n\n{wrappers}\n",
    )
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        f"from services.demo.runtime import {imports}\n\n{tests}\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = index_queries.inspect_symbol(connection, "function:target", limit=20)

    assert result["indirect_test_count"] == 12
    assert result["indirect_tests_truncated"] is True
    assert len(result["indirect_tests"]) == 8
    assert len(json.dumps(result, sort_keys=True).encode()) < 24_000


def test_inspect_aggregates_test_callers_of_direct_test_helpers(tmp_path: Path) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map import index_queries

    _write(tmp_path, "services/demo/runtime.py", "def target() -> int:\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        "from services.demo.runtime import target\n\n"
        "def _helper() -> int:\n"
        "    return target() if True else _helper()\n\n"
        "def test_target_through_helper() -> None:\n"
        "    assert _helper() == 1\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = index_queries.inspect_symbol(connection, "function:target", limit=20)

    assert [item["name"] for item in result["tests"]] == ["_helper"]
    assert result["indirect_test_count"] == 1
    assert [item["test"]["name"] for item in result["indirect_tests"]] == [
        "test_target_through_helper"
    ]
    assert result["indirect_tests"][0]["hops"] == 2
    assert [edge["kind"] for edge in result["indirect_tests"][0]["edges"]] == [
        "calls",
        "tests",
    ]


def test_architecture_overview_reports_boundaries_hotspots_tests_and_cycles(
    tmp_path: Path,
) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    _write(
        tmp_path,
        "services/alpha/api.py",
        """
        from services.beta.runtime import target

        def caller() -> int:
            return target()
        """,
    )
    _write(
        tmp_path,
        "services/beta/runtime.py",
        """
        from services.alpha.api import caller

        def target() -> int:
            return 1
        """,
    )
    _write(
        tmp_path,
        "services/alpha/tests/test_api.py",
        """
        from services.alpha.api import caller

        def test_caller() -> None:
            assert caller() == 1
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        result = architecture_overview(
            connection,
            component="services/alpha",
            path_prefix=None,
            source_class="production",
            profile="release",
            limit=20,
        )

    assert result["topology"]["component_count"] == 1
    assert result["topology"]["components"][0]["component"] == "services/alpha"
    assert any(item["target"] == "services/beta" for item in result["boundary_counts"])
    caller = next(item for item in result["hotspots"] if item["name"] == "caller")
    assert caller["direct_test_count"] == 1
    assert caller["directly_untested"] is False
    assert any(cycle["module_count"] == 2 for cycle in result["dependency_cycles"])
    hotspot_queries = [statement for statement in statements if "WITH scoped_nodes AS" in statement]
    assert len(hotspot_queries) == 1
    assert "profile_edges" in hotspot_queries[0]
    assert "SELECT count(*) FROM edge_relations e WHERE e.dst = n.id" not in hotspot_queries[0]


def test_architecture_overview_boundary_evidence_truncation_requires_omission() -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY,
                kind TEXT,
                name TEXT,
                qualname TEXT,
                path TEXT,
                line INTEGER,
                end_line INTEGER,
                is_test INTEGER
            );
            CREATE TABLE edge_relations (
                id INTEGER PRIMARY KEY,
                src INTEGER,
                dst INTEGER,
                kind TEXT,
                path TEXT,
                line INTEGER,
                evidence TEXT,
                confidence TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO nodes VALUES (?, 'function', ?, ?, ?, 1, 1, 0)",
            [
                (1, "alpha", "services.alpha.api.alpha", "services/alpha/api.py"),
                (2, "beta", "services.beta.api.beta", "services/beta/api.py"),
                (3, "gamma", "services.gamma.api.gamma", "services/gamma/api.py"),
                (4, "delta", "services.delta.api.delta", "services/delta/api.py"),
            ],
        )
        connection.execute(
            "INSERT INTO edge_relations "
            "VALUES (1, 1, 2, 'calls', 'services/alpha/api.py', 1, '', 'exact')"
        )

        exact_limit = architecture_overview(
            connection,
            component=None,
            path_prefix=None,
            source_class="production",
            profile="runtime",
            limit=1,
        )

        connection.execute(
            "INSERT INTO edge_relations "
            "VALUES (2, 3, 4, 'calls', 'services/gamma/api.py', 1, '', 'exact')"
        )
        omitted_evidence = architecture_overview(
            connection,
            component=None,
            path_prefix=None,
            source_class="production",
            profile="runtime",
            limit=1,
        )

    assert exact_limit["boundaries_truncated"] is False
    assert omitted_evidence["boundaries_truncated"] is True


@pytest.mark.parametrize(
    ("component", "path_prefix"),
    [("services/demo", None), (None, "services/demo")],
)
def test_architecture_overview_scope_is_directory_bound(
    tmp_path: Path,
    component: str | None,
    path_prefix: str | None,
) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    _write(
        tmp_path,
        "services/demo/runtime.py",
        """
        from services.external.target import target

        def demo_entry() -> int:
            return target()
        """,
    )
    _write(tmp_path, "services/demo/cycle_left.py", "from services.demo.cycle_right import right\n")
    _write(
        tmp_path,
        "services/demo/cycle_right.py",
        "from services.demo.cycle_left import cycle_left\n",
    )
    _write(tmp_path, "services/external/target.py", "def target() -> int:\n    return 1\n")
    _write(
        tmp_path,
        "services/demo2/runtime.py",
        """
        from services.external.target import target

        def demo2_entry() -> int:
            return target()
        """,
    )
    _write(
        tmp_path, "services/demo2/cycle_left.py", "from services.demo2.cycle_right import right\n"
    )
    _write(
        tmp_path,
        "services/demo2/cycle_right.py",
        "from services.demo2.cycle_left import cycle_left\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = architecture_overview(
            connection,
            component=component,
            path_prefix=path_prefix,
            source_class="production",
            profile="release",
            limit=20,
        )

    assert result["topology"]["component_count"] == 1
    assert result["topology"]["components"][0]["component"] == "services/demo"
    assert all(item["path"].startswith("services/demo/") for item in result["hotspots"])
    assert {(item["source"], item["target"]) for item in result["boundary_counts"]} == {
        ("services/demo", "services/external")
    }
    assert all(
        "services/demo2" not in {item["source"], item["target"]}
        for item in result["boundary_counts"]
    )
    assert result["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": ["services.demo.cycle_left", "services.demo.cycle_right"],
            "modules_truncated": False,
        }
    ]


def test_architecture_overview_test_scope_includes_test_hotspots(tmp_path: Path) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        def helper() -> int:
            return 1

        def test_runtime() -> None:
            assert helper() == 1
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = architecture_overview(
            connection,
            component="services/demo",
            path_prefix=None,
            source_class="test",
            profile="runtime",
            limit=20,
        )

    assert {item["name"] for item in result["hotspots"]} == {"helper", "test_runtime"}
    assert all(item["path"].startswith("services/demo/tests/") for item in result["hotspots"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("component", "services/../forge"),
        ("path_prefix", "services//forge"),
        ("path_prefix", "services\\forge"),
        ("path_prefix", "/services/forge"),
    ],
)
def test_architecture_overview_rejects_noncanonical_scope_paths(field: str, value: str) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    arguments: dict[str, object] = {
        "component": "services/forge",
        "path_prefix": None,
        "source_class": "production",
        "profile": "release",
        "limit": 20,
    }
    arguments[field] = value

    with pytest.raises(LocalEvidenceInvalidArgumentError, match=rf"overview {field} is invalid"):
        architecture_overview(sqlite3.connect(":memory:"), **arguments)  # type: ignore[arg-type]

    from contextunity.forge.workspace.code_map_operations import validate_query_parameters

    with pytest.raises(LocalEvidenceInvalidArgumentError, match=rf"overview {field} is invalid"):
        validate_query_parameters(
            operation="overview",
            selector=None,
            selector_to=None,
            depth=None,
            direction=None,
            view=None,
            profile="release",
            with_rationale=None,
            component=arguments["component"],  # type: ignore[arg-type]
            path_prefix=arguments["path_prefix"],  # type: ignore[arg-type]
            source_class="production",
        )


def test_architecture_overview_source_class_filters_hotspots_and_cycles(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    _write(
        tmp_path,
        "services/demo/runtime_left.py",
        """
        from services.demo.runtime_right import runtime_right

        def runtime_left() -> None:
            runtime_right()
        """,
    )
    _write(
        tmp_path,
        "services/demo/runtime_right.py",
        """
        from services.demo.runtime_left import runtime_left

        def runtime_right() -> None:
            runtime_left()
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_cycle_left.py",
        """
        from services.demo.tests.test_cycle_right import test_cycle_right

        def test_cycle_left() -> None:
            test_cycle_right()
        """,
    )
    _write(
        tmp_path,
        "services/demo/tests/test_cycle_right.py",
        """
        from services.demo.tests.test_cycle_left import test_cycle_left

        def test_cycle_right() -> None:
            test_cycle_left()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        production = architecture_overview(
            connection,
            component="services/demo",
            path_prefix=None,
            source_class="production",
            profile="release",
            limit=20,
        )
        test = architecture_overview(
            connection,
            component="services/demo",
            path_prefix=None,
            source_class="test",
            profile="release",
            limit=20,
        )

    assert all("/tests/" not in item["path"] for item in production["hotspots"])
    assert all("/tests/" in item["path"] for item in test["hotspots"])
    assert production["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": ["services.demo.runtime_left", "services.demo.runtime_right"],
            "modules_truncated": False,
        }
    ]
    assert test["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": [
                "services.demo.tests.test_cycle_left",
                "services.demo.tests.test_cycle_right",
            ],
            "modules_truncated": False,
        }
    ]


def test_architecture_overview_handles_deep_cycle_with_deterministic_truncation() -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    modules = [f"services.deep.module_{index:04d}" for index in range(1_201)]
    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY,
                kind TEXT,
                name TEXT,
                qualname TEXT,
                path TEXT,
                line INTEGER,
                end_line INTEGER,
                is_test INTEGER
            );
            CREATE TABLE edge_relations (
                id INTEGER PRIMARY KEY,
                src INTEGER,
                dst INTEGER,
                kind TEXT,
                path TEXT,
                line INTEGER,
                evidence TEXT,
                confidence TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO nodes VALUES (?, 'module', ?, ?, ?, 1, 1, 0)",
            [
                (index + 1, module.rsplit(".", 1)[-1], module, f"services/deep/{index:04d}.py")
                for index, module in enumerate(modules)
            ],
        )
        connection.executemany(
            "INSERT INTO edge_relations VALUES (?, ?, ?, 'imports', ?, 1, '', 'exact')",
            [
                (
                    index + 1,
                    index + 1,
                    (index + 1) % len(modules) + 1,
                    f"services/deep/{index:04d}.py",
                )
                for index in range(len(modules))
            ],
        )
        result = architecture_overview(
            connection,
            component="services/deep",
            path_prefix=None,
            source_class="production",
            profile="release",
            limit=3,
        )

    assert result["dependency_cycles"] == [
        {
            "module_count": len(modules),
            "modules": modules[:3],
            "modules_truncated": True,
        }
    ]
    assert result["dependency_cycles_truncated"] is False


def test_architecture_overview_scoped_cycle_crosses_multiple_external_modules(
    tmp_path: Path,
) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    sources = {
        "services/inside/a.py": "from services.external.x import external\n",
        "services/external/x.py": "from services.bridge.y import bridge\n",
        "services/bridge/y.py": "from services.inside.b import inside_b\n",
        "services/inside/b.py": "from services.inside.a import inside_a\n",
        "services/unrelated/left.py": "from services.unrelated.right import right\n",
        "services/unrelated/right.py": "from services.unrelated.left import left\n",
    }
    for path, source in sources.items():
        _write(tmp_path, path, source)
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = architecture_overview(
            connection,
            component="services/inside",
            path_prefix=None,
            source_class="production",
            profile="release",
            limit=20,
        )

    assert result["dependency_cycles"] == [
        {
            "module_count": 4,
            "modules": [
                "services.bridge.y",
                "services.external.x",
                "services.inside.a",
                "services.inside.b",
            ],
            "modules_truncated": False,
        }
    ]


def test_quality_snapshot_counts_repeated_raw_occurrences(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/worker.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
            target()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        quality = index_queries.doctor(connection)["quality"]["edges"]
        unique_relations = int(connection.execute("SELECT count(*) FROM edges").fetchone()[0])
        raw_occurrences = int(
            connection.execute("SELECT sum(occurrence_count) FROM edges").fetchone()[0]
        )

    assert raw_occurrences > unique_relations
    assert quality["raw_occurrences"] == raw_occurrences
    assert quality["unique_relations"] == unique_relations
    assert quality["repeated_relations"] == raw_occurrences - unique_relations


def test_query_owner_imports_counts_from_inventory_not_builder() -> None:
    """Keep query projections dependent on the lowest inventory owner, never its facade."""
    tree = ast.parse(Path(index_queries.__file__).read_text(encoding="utf-8"))
    imports = {
        (node.level, node.module, alias.name)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }

    assert (1, "index_inventory", "counts") in imports
    assert (1, "index_builder", "counts") not in imports


def test_graph_analysis_is_read_only_bounded_and_allowlisted(tmp_path: Path) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_analysis import analyze_graph
    from contextunity.forge.workspace.exceptions import (
        LocalEvidenceInvalidArgumentError,
        LocalEvidenceUnavailableError,
    )

    _write(tmp_path, "services/demo/runtime.py", "def target() -> int:\n    return 1\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        before = int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0])
        result = analyze_graph(
            connection,
            "SELECT kind, count(*) AS total FROM nodes GROUP BY kind ORDER BY total DESC",
            limit=10,
        )
        assert result["columns"] == ["kind", "total"]
        assert result["row_count"] >= 1
        assert len(result["query_digest"]) == 64
        assert int(connection.execute("SELECT count(*) FROM nodes").fetchone()[0]) == before
        recursive = analyze_graph(
            connection,
            "WITH RECURSIVE numbers(n) AS (VALUES(1) UNION ALL "
            "SELECT n + 1 FROM numbers WHERE n < 3) SELECT n FROM numbers",
            limit=10,
        )
        assert recursive["rows"] == [[1], [2], [3]]

        for rejected in (
            "DELETE FROM nodes",
            "PRAGMA table_info(nodes)",
            "SELECT * FROM sqlite_master",
            "SELECT random() FROM nodes",
            "SELECT * FROM nodes; SELECT * FROM edges",
            "SELECT group_concat(kind) AS kinds FROM nodes",
            "SELECT GROUP_CONCAT ( kind, '|' ) AS kinds FROM nodes",
            "WITH aggregates AS (SELECT group_concat(kind) AS kinds FROM nodes) "
            "SELECT kinds FROM aggregates",
        ):
            with pytest.raises(LocalEvidenceInvalidArgumentError):
                analyze_graph(connection, rejected, limit=10)

        bounded = analyze_graph(connection, "SELECT id FROM nodes ORDER BY id", limit=1)
        assert bounded["row_count"] == 1
        assert bounded["truncated"] is True
        with pytest.raises(LocalEvidenceUnavailableError, match="execution budget"):
            analyze_graph(
                connection,
                "WITH RECURSIVE forever(n) AS (VALUES(1) UNION ALL "
                "SELECT n + 1 FROM forever) SELECT sum(n) FROM forever",
                limit=10,
            )


def test_inspect_returns_typed_partial_when_source_changed_after_index_resolution(
    tmp_path: Path,
) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map import index_queries
    from contextunity.forge.workspace.code_map_inspection import attach_source
    from contextunity.forge.workspace.identity import LocalWorkspace

    source = tmp_path / "services/demo/runtime.py"
    _write(tmp_path, "services/demo/runtime.py", "def target() -> None:\n    return None\n")
    cache = tmp_path / ".cache"
    database = cache / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-inspect-stale",
    )
    source.write_text("def target() -> None:\n    raise RuntimeError\n", encoding="utf-8")

    with sqlite3.connect(database) as connection:
        result = index_queries.inspect_symbol(connection, "function:target")
        partial = attach_source(connection, workspace, result, context_lines=1)

    assert partial["status"] == "stale"
    assert partial["source"] is None
    assert partial["source_status"] == "digest_mismatch"
    assert partial["symbol_status"] == "stale_candidate"
    assert partial["relationships_status"] == "stale"
    assert partial["refresh_required"] is True
    assert "RuntimeError" not in str(partial)


def test_attach_source_context_bounds_include_both_sides_of_python_symbols(tmp_path: Path) -> None:
    """Keep symbol capture bounded separately from requested trailing context."""
    import sqlite3

    from contextunity.forge.workspace.code_map import index_queries
    from contextunity.forge.workspace.code_map_inspection import attach_source
    from contextunity.forge.workspace.identity import LocalWorkspace

    lines = [*(f"# before-{line}" for line in range(1, 40))]
    lines.extend(("def target() -> int:", "    return 1"))
    lines.extend(f"# after-{line}" for line in range(42, 101))
    _write(tmp_path, "services/demo/runtime.py", "\n".join(lines) + "\n")
    cache = tmp_path / ".cache"
    database = cache / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-inspect-context",
    )
    expected = {
        0: (40, 41),
        1: (39, 42),
        2: (38, 43),
        30: (10, 71),
        32: (8, 73),
    }

    with sqlite3.connect(database) as connection:
        for context_lines, (start_line, end_line) in expected.items():
            result = attach_source(
                connection,
                workspace,
                index_queries.inspect_symbol(connection, "function:target"),
                context_lines=context_lines,
            )
            source = result["source"]
            assert isinstance(source, dict)
            assert (source["start_line"], source["end_line"]) == (start_line, end_line)
            assert source["content"].splitlines()[0] == lines[start_line - 1]
            assert source["content"].splitlines()[-1] == lines[end_line - 1]

    assert "# before-38" in result["source"]["content"]
    assert "# after-43" in result["source"]["content"]


@pytest.mark.asyncio
async def test_removal_tool_failure_is_sanitized_and_config_gated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from fastmcp.exceptions import ToolError

    from contextunity.forge.mcp import server
    from contextunity.forge.workspace import service as tools

    def explode(
        baseline_revision: str,
        corpus_paths: list[str],
        forbidden: list[dict[str, str]],
    ) -> dict[str, object]:
        del baseline_revision, corpus_paths, forbidden
        raise RuntimeError("secret removal detail")

    monkeypatch.setattr(tools, "code_map_prove_removal", explode)
    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=True)
    )
    local = server.create_local_mcp()
    with pytest.raises(ToolError) as captured:
        await local.call_tool(
            "code_map_prove_removal",
            {
                "baseline_revision": "a" * 40,
                "corpus_paths": ["extensions/commerce/src"],
                "forbidden": [
                    {
                        "kind": "module_path",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    }
                ],
            },
        )
    assert str(captured.value) == "Error calling tool 'code_map_prove_removal'"
    assert "secret removal detail" not in str(captured.value)

    monkeypatch.setattr(
        server, "_get_forge_config", lambda: SimpleNamespace(workspace_tools_enabled=False)
    )
    disabled = server.create_local_mcp()
    assert "code_map_prove_removal" not in {tool.name for tool in await disabled.list_tools()}


def test_static_removal_tool_has_one_concrete_owner_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    checker = getattr(removal_proof, "prove_removal", None)
    tool = getattr(workspace_service, "code_map_prove_removal", None)

    assert callable(checker), "static removal checker is missing"
    assert callable(tool), "stdio removal-proof facade is missing"
    parameters = set(inspect.signature(tool).parameters)
    assert {"baseline_revision", "corpus_paths", "forbidden"} <= parameters
    assert "command" not in parameters and "test_argv" not in parameters

    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    request_model = getattr(contracts, "RemovalProofRequest")
    response_model = getattr(contracts, "RemovalProofResponse")
    with pytest.raises(ValidationError):
        request_model(
            baseline_revision="bad",
            corpus_paths=[],
            forbidden=[],
        )
    request = request_model(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce/src"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "contextunity.commerce.catalogue.admin",
                "replacement_selector": "module:contextunity.commerce.catalogue.admin.product",
            }
        ],
    )
    assert len(request.corpus_paths) == 1
    assert "proven_absent" not in str(response_model.model_json_schema())
    assert {
        "outcome",
        "baseline_revision",
        "worktree_fingerprint",
        "dimensions",
        "findings",
        "replacements",
        "excluded_count",
        "generated_count",
        "parse_failed_count",
        "truncated",
    } <= set(response_model.model_fields)

    _write(
        tmp_path,
        "extensions/commerce/src/contextunity/commerce/catalogue/admin/product.py",
        "",
    )
    fingerprints = iter(("a" * 64, "b" * 64, *("a" * 64 for _ in range(6))))
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: next(fingerprints))
    result = checker(tmp_path, request)
    assert result.outcome == "unresolved"
    assert result.worktree_fingerprint == "a" * 64


@pytest.mark.parametrize("changed_dimension", ["graph", "residual", "git", "replacement"])
def test_static_removal_fences_fingerprint_around_every_dimension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed_dimension: str,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    checker = getattr(removal_proof, "prove_removal", None)
    assert callable(checker), "static removal checker is missing"
    _write(tmp_path, "extensions/commerce/src/replacement/module.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce/src"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    dimensions = ("graph", "residual", "git", "replacement")
    fingerprints: list[str] = []
    for dimension in dimensions:
        fingerprints.extend(["a" * 64, "b" * 64 if dimension == changed_dimension else "a" * 64])
    observed = iter(fingerprints)
    monkeypatch.setattr(
        removal_proof,
        "worktree_fingerprint",
        lambda _root: next(observed),
    )

    result = checker(tmp_path, request)

    assert result.outcome == "unresolved"
    changed = next(item for item in result.dimensions if item.name == changed_dimension)
    assert changed.status == "fingerprint_changed"
    assert list(observed) == [], "checker skipped a per-dimension fingerprint fence"


def test_static_removal_fence_encloses_dimension_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    changed = False
    original_scan = removal_proof._scan_files

    def mutate_during_scan(root: Path, paths: list[Path]) -> object:
        nonlocal changed
        result = original_scan(root, paths)
        changed = True
        return result

    monkeypatch.setattr(removal_proof, "_scan_files", mutate_during_scan)
    monkeypatch.setattr(
        removal_proof,
        "worktree_fingerprint",
        lambda _root: ("b" if changed else "a") * 64,
    )

    result = removal_proof.prove_removal(tmp_path, request)

    graph = next(item for item in result.dimensions if item.name == "graph")
    assert graph.status == "fingerprint_changed"
    assert result.outcome == "unresolved"


def test_static_removal_scans_previously_omitted_corpus_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    for relative in (
        "extensions/commerce/node_modules/residual.txt",
        "extensions/commerce/generated/client.py",
        "extensions/commerce/package-lock.json",
    ):
        _write(tmp_path, relative, "legacy.module.py\n")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    residual_paths = {item.path for item in result.findings if item.dimension == "residual"}
    assert residual_paths == {
        "extensions/commerce/generated/client.py",
        "extensions/commerce/node_modules/residual.txt",
        "extensions/commerce/package-lock.json",
    }
    assert result.outcome == "unresolved"


def test_static_removal_resolves_commerce_relative_imports_before_identity_comparison(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    legacy = "extensions/commerce/src/contextunity/commerce/mcp/tools/matching.py"
    consumer = "extensions/commerce/src/contextunity/commerce/mcp/tools/consumer.py"
    replacement = "extensions/commerce/src/contextunity/commerce/mcp/tools/replacement.py"
    _write(tmp_path, legacy, "def legacy() -> None: pass\n")
    _write(tmp_path, consumer, "from .matching import legacy\n")
    git = _seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    (tmp_path / legacy).unlink()
    _write(tmp_path, replacement, "def replacement() -> None: pass\n")
    request = contracts.RemovalProofRequest(
        baseline_revision=baseline,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "contextunity.commerce.mcp.tools.matching.py",
                "replacement_selector": "module:contextunity.commerce.mcp.tools.replacement",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    graph_findings = [item for item in result.findings if item.dimension == "graph"]
    assert result.outcome == "unresolved"
    assert [(item.path, item.evidence) for item in graph_findings] == [
        (consumer, "contextunity.commerce.mcp.tools.matching")
    ]


def test_static_removal_replacement_requires_exact_repository_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(
        tmp_path,
        "extensions/commerce/src/comment.py",
        "# replacement.module is mentioned, but no replacement package exists\n",
    )
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "replacement_unproven"
    assert result.replacements[0].status == "unresolved"


def test_static_removal_git_proof_rejects_same_suffix_decoy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    decoy = "extensions/commerce/archive/legacy/module.py"
    _write(tmp_path, decoy, "")
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    git = _seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    (tmp_path / decoy).unlink()
    request = contracts.RemovalProofRequest(
        baseline_revision=baseline,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    git_findings = [item for item in result.findings if item.dimension == "git"]
    assert len(git_findings) == 1
    assert git_findings[0].kind == "deletion_unproven"
    assert result.outcome == "unresolved"


@pytest.mark.parametrize(
    "mutation",
    [
        {"corpus_paths": []},
        {"corpus_paths": [f"path-{index}" for index in range(33)]},
        {"corpus_paths": ["x" * 513]},
        {"corpus_paths": ["/absolute/path"]},
        {"corpus_paths": ["extensions/../escape"]},
        {"forbidden": []},
        {
            "forbidden": [
                {
                    "kind": "symbol",
                    "value": f"legacy-{index}",
                    "replacement_selector": "symbol:replacement",
                }
                for index in range(65)
            ]
        },
        {
            "forbidden": [
                {
                    "kind": "symbol",
                    "value": "x" * 513,
                    "replacement_selector": "symbol:replacement",
                }
            ]
        },
        {
            "forbidden": [
                {
                    "kind": "symbol",
                    "value": "legacy",
                    "replacement_selector": "x" * 513,
                }
            ]
        },
        {"command": "git status"},
        {"test_argv": ["pytest"]},
    ],
    ids=[
        "corpus-empty",
        "corpus-over-count",
        "corpus-path-over-max",
        "corpus-path-absolute",
        "corpus-path-traversal",
        "forbidden-empty",
        "forbidden-over-count",
        "forbidden-value-over-max",
        "replacement-over-max",
        "command-extra",
        "test-argv-extra",
    ],
)
def test_removal_request_rejects_every_bound_and_command_ingress(
    mutation: dict[str, object],
) -> None:
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    request_model = getattr(contracts, "RemovalProofRequest")
    payload: dict[str, object] = {
        "baseline_revision": "a" * 40,
        "corpus_paths": ["extensions/commerce/src"],
        "forbidden": [
            {
                "kind": "symbol",
                "value": "legacy",
                "replacement_selector": "symbol:replacement",
            }
        ],
    }
    payload.update(mutation)
    with pytest.raises(ValidationError):
        request_model(**payload)


@pytest.mark.parametrize(
    ("outcome", "dimension", "status", "counts", "is_truncated"),
    [
        ("not_found_in_graph", "graph", "not_found", (0, 0, 0), False),
        ("incomplete_corpus", "corpus", "incomplete", (1, 1, 1), False),
        ("truncated", "residual", "truncated", (0, 0, 0), True),
        ("replacement_unproven", "replacement", "unresolved", (0, 0, 0), False),
    ],
)
def test_every_incomplete_static_outcome_blocks_absence_proof(
    outcome: str,
    dimension: str,
    status: str,
    counts: tuple[int, int, int],
    is_truncated: bool,
) -> None:
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    response_model = getattr(contracts, "RemovalProofResponse")
    excluded, generated, parse_failed = counts
    payload = {
        "outcome": outcome,
        "baseline_revision": "a" * 40,
        "worktree_fingerprint": "f" * 64,
        "corpus_fingerprint": "c" * 64,
        "dimensions": [{"name": dimension, "status": status, "finding_count": 1}],
        "findings": [{"kind": dimension, "value": "bounded evidence"}],
        "replacements": [],
        "excluded_count": excluded,
        "generated_count": generated,
        "parse_failed_count": parse_failed,
        "truncated": is_truncated,
    }
    response = response_model.model_validate(payload)
    assert response.outcome == outcome
    assert response.outcome != "static_absence_proven"
    with pytest.raises(ValidationError):
        response_model.model_validate({**payload, "outcome": "static_absence_proven"})


def test_removal_checker_rejects_symlink_escape(tmp_path: Path) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    outside = tmp_path.parent / "outside-corpus"
    outside.mkdir(exist_ok=True)
    (tmp_path / "escape").symlink_to(outside, target_is_directory=True)
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["escape"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        removal_proof.prove_removal(tmp_path, request)


def test_removal_response_budget_prunes_complete_records_and_types_truncation() -> None:
    from contextunity.forge.workspace.code_map_response import (
        _MAX_OUTPUT_BYTES,
        budget_code_map_result,
    )

    findings = [
        {
            "dimension": "residual",
            "kind": "module_path",
            "value": f"legacy.{index}",
            "path": f"extensions/commerce/{index}.py",
            "line": index + 1,
            "evidence": "x" * 400,
        }
        for index in range(1000)
    ]
    result = budget_code_map_result(
        {
            "outcome": "unresolved",
            "baseline_revision": "a" * 40,
            "worktree_fingerprint": "f" * 64,
            "dimensions": [
                {"name": "residual", "status": "failed", "finding_count": len(findings)}
            ],
            "findings": findings,
            "replacements": [],
            "excluded_count": 0,
            "generated_count": 0,
            "parse_failed_count": 0,
            "truncated": False,
        },
        item_limit=1000,
    )
    assert result["outcome"] == "truncated" and result["truncated"] is True
    assert len(json.dumps(result, ensure_ascii=False).encode()) <= _MAX_OUTPUT_BYTES
    assert 0 < len(result["findings"]) < len(findings)
    assert result["findings"] == findings[: len(result["findings"])]


def test_declared_commerce_collisions_are_cleanly_removed() -> None:
    repository = Path(__file__).resolve().parents[3]
    collisions = (
        "extensions/commerce/src/contextunity/commerce/catalogue/admin.py",
        "extensions/commerce/src/contextunity/commerce/harvester/utils.py",
        "extensions/commerce/src/contextunity/commerce/mcp/tools/matching.py",
        "extensions/commerce/src/contextunity/commerce/mcp/tools/products.py",
        "extensions/commerce/src/contextunity/commerce/mcp/tools/suppliers.py",
    )

    remaining = [relative for relative in collisions if (repository / relative).exists()]
    assert remaining == [], f"legacy collision paths remain: {remaining}"

    replacements = (
        "contextunity.commerce.catalogue.admin",
        "contextunity.commerce.harvester.utils",
        "contextunity.commerce.mcp.tools.matching",
        "contextunity.commerce.mcp.tools.products",
        "contextunity.commerce.mcp.tools.suppliers",
    )
    for name in replacements:
        spec = importlib.util.find_spec(name)
        assert spec is not None and spec.submodule_search_locations is not None
        assert spec.origin is not None and spec.origin.endswith("/__init__.py")


@pytest.mark.parametrize("schema_value", ["4", "5", "future", None])
def test_index_current_predicate_requires_exact_schema_version(
    tmp_path: Path,
    schema_value: str | None,
) -> None:
    _write(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        if schema_value is None:
            connection.execute("DELETE FROM metadata WHERE key='schema_version'")
        else:
            connection.execute(
                "UPDATE metadata SET value=? WHERE key='schema_version'", (schema_value,)
            )
        connection.commit()

    assert index_builder.is_current(tmp_path, database) is False
    assert index_builder.build(tmp_path, database)["status"] == "rebuilt"
    with sqlite3.connect(database) as connection:
        assert (
            connection.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()[
                0
            ]
            == SCHEMA_VERSION
        )


def test_discovery_limit_does_not_bound_fixed_candidate_metadata() -> None:
    from contextunity.forge.workspace.code_map_response import validate_result_bounds

    validate_result_bounds(
        {
            "candidates": [
                {
                    "match_reasons": [
                        "exact_identifier",
                        "all_terms",
                        "production_class",
                    ]
                }
            ],
            "incomplete_reasons": ["excluded_files", "parse_errors"],
        },
        limit=1,
    )


def test_discovery_sql_work_is_page_bounded(tmp_path: Path) -> None:
    body = "\n".join(f"def shared_owner_{index}() -> None: pass" for index in range(300))
    _write(tmp_path, "services/demo/owners.py", body)
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(
            lambda statement: (
                statements.append(statement)
                if statement.lstrip().upper().startswith("SELECT")
                else None
            )
        )
        result = index_queries.discover(
            connection,
            query_text="shared owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
    assert result["total"] == 300
    assert len(result["candidates"]) == 1
    assert result["truncated"] is True
    assert len(statements) <= 12, "discovery regressed to per-corpus-candidate SQL"


def test_package_qualified_rpc_identity_disambiguates_equal_services(tmp_path: Path) -> None:
    for package in ("alpha", "beta"):
        _write(
            tmp_path,
            f"packages/core/protos/{package}.proto",
            f"""
            syntax = "proto3";
            package {package};
            message Request {{}}
            message Response {{}}
            service DemoService {{
              rpc Ping(Request) returns (Response);
            }}
            """,
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        alpha = index_queries.resolve_selector(connection, "rpc:alpha.DemoService.Ping")
        beta = index_queries.resolve_selector(connection, "rpc:beta.DemoService.Ping")
        short = index_queries.resolve_selector(connection, "rpc:DemoService.Ping")
        contract_edges = connection.execute(
            "SELECT src, dst, kind FROM edge_relations "
            "WHERE src IN (?, ?) AND kind IN ('request_type', 'response_type')",
            (alpha[0], beta[0]),
        ).fetchall()
    assert len(alpha) == len(beta) == 1
    assert alpha != beta
    assert len(short) == 2
    assert len(contract_edges) == 4


def test_package_initializer_relative_imports_keep_package_context(tmp_path: Path) -> None:
    _write(tmp_path, "packages/demo/src/pkg/__init__.py", "parent_symbol = 1\n")
    _write(
        tmp_path,
        "packages/demo/src/pkg/sub/__init__.py",
        "from . import sibling\nfrom .child import Thing\nfrom .. import parent_symbol\n",
    )
    _write(tmp_path, "packages/demo/src/pkg/sub/sibling.py", "value = 1\n")
    _write(tmp_path, "packages/demo/src/pkg/sub/child.py", "class Thing: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        imported = {
            str(row[0])
            for row in connection.execute(
                "SELECT d.qualname FROM edge_relations e "
                "JOIN nodes s ON s.id=e.src JOIN nodes d ON d.id=e.dst "
                "WHERE s.qualname='pkg.sub' AND e.kind='imports'"
            )
        }

    assert {"pkg.sub.sibling", "pkg.sub.child", "pkg.sub.child.Thing"} <= imported


def test_relative_import_above_package_root_creates_no_false_alias(tmp_path: Path) -> None:
    _write(tmp_path, "packages/demo/src/pkg/__init__.py", "from ..ghost import value\n")
    _write(tmp_path, "packages/demo/src/ghost.py", "value = 1\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        imported = connection.execute(
            "SELECT count(*) FROM edge_relations e "
            "JOIN nodes s ON s.id=e.src JOIN nodes d ON d.id=e.dst "
            "WHERE s.qualname='pkg' AND e.kind='imports' AND d.qualname LIKE 'ghost%'"
        ).fetchone()[0]

    assert imported == 0


def test_removal_graph_rejects_suffixless_import_of_distinct_deleted_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/src/consumer.py", "from legacy.module import value\n")
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert any(
        item.dimension == "graph" and item.path.endswith("consumer.py") for item in result.findings
    )
    assert result.outcome != "static_absence_proven"


def test_removal_missing_declared_corpus_is_incomplete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce", "services/missing"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count > 0


@pytest.mark.parametrize(
    ("entry_limit", "file_limit", "byte_limit", "file_count", "contents"),
    [
        pytest.param(2, 10, 1024, 3, "x", id="directory-entries"),
        pytest.param(10, 2, 1024, 3, "x", id="eligible-files"),
        pytest.param(10, 10, 4, 1, "oversized-file", id="corpus-bytes"),
    ],
)
def test_removal_corpus_traversal_stops_at_declared_capacity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entry_limit: int,
    file_limit: int,
    byte_limit: int,
    file_count: int,
    contents: str,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", entry_limit)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", file_limit)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", byte_limit)
    monkeypatch.setattr(
        Path,
        "rglob",
        lambda *_args, **_kwargs: pytest.fail("removal traversal must not materialize rglob"),
    )
    for index in range(file_count):
        _write(tmp_path, f"extensions/commerce/large/{index}.txt", contents)
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    corpus = next(item for item in result.dimensions if item.name == "corpus")
    assert result.outcome == "incomplete_corpus"
    assert corpus.status == "incomplete"
    assert result.excluded_count >= 1


@pytest.mark.parametrize(
    ("bound", "limit", "exact_count", "overflow_count"),
    [
        pytest.param("entries", 2, 2, 3, id="entries"),
        pytest.param("files", 2, 2, 3, id="files"),
        pytest.param("bytes", 2, 2, 3, id="bytes"),
    ],
)
def test_removal_corpus_capacity_accepts_exactly_and_rejects_plus_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bound: str,
    limit: int,
    exact_count: int,
    overflow_count: int,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    root = tmp_path / "corpus"
    root.mkdir()
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", 100)
    monkeypatch.setattr(removal_proof, f"_MAX_CORPUS_{bound.upper()}", limit)

    for index in range(exact_count):
        _write(root, f"{index}.txt", "x")
    exact = removal_proof._scan_files(tmp_path, [root])
    assert exact.excluded == 0
    assert len(exact.files) == exact_count

    for index in range(exact_count, overflow_count):
        _write(root, f"{index}.txt", "x")
    overflow = removal_proof._scan_files(tmp_path, [root])
    assert overflow.excluded == 1
    assert len(overflow.files) == exact_count


def test_removal_corpus_accepts_an_empty_declared_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    (tmp_path / "extensions/commerce").mkdir(parents=True)
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "replacement_unproven"
    assert result.excluded_count == result.parse_failed_count == 0
    assert all(item.name != "corpus" for item in result.dimensions)


def test_removal_corpus_scans_dot_nested_and_large_ignored_generated_trees(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", 1024)
    for index in range(3):
        _write(
            tmp_path,
            f".dot/nested/node_modules/generated/{index}.txt",
            "legacy.module.py\n" if index == 2 else "clean\n",
        )
    _write(tmp_path, ".dot/nested/replacement/module/__init__.py", "")
    complete_inventory = removal_proof._scan_files(tmp_path, [tmp_path])
    assert {
        ".dot/nested/node_modules/generated/0.txt",
        ".dot/nested/node_modules/generated/1.txt",
        ".dot/nested/node_modules/generated/2.txt",
    } <= {path.relative_to(tmp_path).as_posix() for path in complete_inventory.files}
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 2)
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["."],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.excluded_count >= 1
    assert not any(item.path and item.path.endswith("2.txt") for item in result.findings)


def test_removal_corpus_marks_internal_directory_symlink_incomplete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "hidden/residual.txt", "legacy.module.py\n")
    _write(tmp_path, "extensions/commerce/replacement/module/__init__.py", "")
    (tmp_path / "extensions/commerce/linked").symlink_to(
        tmp_path / "hidden", target_is_directory=True
    )
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.excluded_count >= 1
    assert not any(item.dimension in {"graph", "residual"} for item in result.findings)


@pytest.mark.parametrize("contents", ["def broken(:\n", "clean = True\n"])
def test_removal_corpus_parse_and_read_failures_block_static_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    contents: str,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/source.py", contents)
    _write(tmp_path, "extensions/commerce/replacement/module/__init__.py", "")
    if contents == "clean = True\n":
        original_open = removal_proof.os.open

        def unreadable(path: object, *args: object, **kwargs: object) -> int:
            if os.fspath(path).endswith("source.py"):
                raise PermissionError("unreadable source")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(removal_proof.os, "open", unreadable)
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count >= 1


@pytest.mark.parametrize(
    ("residual_name", "expected_finding"),
    [
        pytest.param("00-residual.txt", True, id="residual-before-overflow"),
        pytest.param("10-residual.txt", False, id="residual-after-overflow"),
    ],
)
def test_removal_corpus_overflow_never_proves_residual_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    residual_name: str,
    expected_finding: bool,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 1)
    clean_name = "10-clean.txt" if residual_name == "00-residual.txt" else "00-clean.txt"
    _write(tmp_path, f"extensions/commerce/{clean_name}", "clean\n")
    _write(tmp_path, f"extensions/commerce/{residual_name}", "legacy.module.py\n")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert any(item.dimension == "residual" for item in result.findings) is expected_finding


def test_removal_corpus_fence_covers_non_code_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/src/consumer.py", "value = 1\n")
    _write(tmp_path, "extensions/commerce/data.json", "{}\n")
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    original = removal_proof._python_imports
    changed = False

    def mutate(path: Path, inventory: object = None) -> tuple[set[str], bool]:
        nonlocal changed
        result = original(path, inventory)
        if not changed:
            _write(tmp_path, "extensions/commerce/data.json", '{"changed": true}\n')
            changed = True
        return result

    monkeypatch.setattr(removal_proof, "_python_imports", mutate)
    result = removal_proof.prove_removal(tmp_path, request)
    graph = next(item for item in result.dimensions if item.name == "graph")
    assert graph.status == "fingerprint_changed"
    assert result.outcome == "unresolved"


def test_removal_finding_collection_is_bounded_before_serialization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    for index in range(160):
        _write(
            tmp_path,
            f"extensions/commerce/src/consumer_{index}.py",
            "import legacy.module\n",
        )
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.outcome == "truncated"
    assert result.truncated is True
    assert len(result.findings) == removal_proof._MAX_FINDINGS
    assert len(result.model_dump_json().encode()) < 512 * 1024


def test_removal_rejects_unavailable_worktree_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError

    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "_worktree_fingerprint", lambda _root: None)
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    with pytest.raises(LocalEvidenceInvariantError, match="fingerprint is unavailable"):
        removal_proof.prove_removal(tmp_path, request)


def test_short_rpc_selector_is_ambiguous_across_packaged_and_unpacked_identity(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "packages/core/protos/unpacked.proto",
        """
        syntax = "proto3";
        message Request {}
        message Response {}
        service DemoService { rpc Ping(Request) returns (Response); }
        """,
    )
    _write(
        tmp_path,
        "packages/core/protos/packaged.proto",
        """
        syntax = "proto3";
        package alpha;
        message Request {}
        message Response {}
        service DemoService { rpc Ping(Request) returns (Response); }
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        short = index_queries.resolve_selector(connection, "rpc:DemoService.Ping")
        packaged = index_queries.resolve_selector(connection, "rpc:alpha.DemoService.Ping")
        impact = index_queries.impact(
            connection,
            "rpc:DemoService.Ping",
            depth=1,
            limit=20,
            view="summary",
            profile="contract",
        )

    assert len(short) == 2
    assert len(set(short)) == 2
    assert len(packaged) == 1
    assert impact["resolution"]["status"] == "ambiguous"
    assert impact["levels"] == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("match_mode", "any"),
        ("component", "services/forge"),
        ("path_prefix", "services/forge"),
        ("source_class", "production"),
        ("cursor", "opaque"),
    ],
)
def test_non_discover_operations_reject_every_discovery_only_parameter(
    field: str,
    value: object,
) -> None:
    from contextunity.forge.workspace.code_map_operations import validate_query_parameters

    arguments: dict[str, object] = {
        "operation": "doctor",
        "selector": None,
        "selector_to": None,
        "depth": None,
        "direction": None,
        "view": None,
        "profile": None,
        "with_rationale": None,
        "query_text": None,
        "match_mode": "all",
        "component": None,
        "path_prefix": None,
        "source_class": None,
        "cursor": None,
    }
    arguments[field] = value
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        validate_query_parameters(**arguments)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("query_text", ""),
        ("component", ""),
        ("path_prefix", ""),
        ("cursor", ""),
    ],
)
async def test_real_fastmcp_rejects_discovery_filters_for_doctor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: str,
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace.identity import LocalWorkspace

    _write(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    cache = tmp_path / ".cache"
    index_builder.build(tmp_path, cache / "code-map.sqlite", force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-admission-red",
    )
    monkeypatch.setattr(code_map_service, "_workspace", lambda: workspace)
    mcp = FastMCP("cu488-admission-red")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool(
                "code_map_query",
                {
                    "operation": "doctor",
                    field: value,
                    "refresh": "never",
                },
            )


@pytest.mark.asyncio
async def test_real_fastmcp_rejects_profile_for_standalone_neighbors() -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("cu488-neighbors-profile")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool(
                "code_map_query",
                {
                    "operation": "neighbors",
                    "selector": "function:owner",
                    "profile": "runtime",
                    "refresh": "never",
                },
            )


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
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.semantic-red.sqlite"
    target.write_bytes(b"prior-valid")

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, object]:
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

    with pytest.raises(ForgeJobConflictError):
        stale_repository.complete_with_fenced_effect(
            stale_claim,
            result_code="rebuilt",
            effect=stale_effect,
            rollback=lambda: target.write_bytes(b"prior"),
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
            rollback=lambda: target.write_bytes(b"prior"),
        )
    status = repository.status(workspace_id="workspace-red", job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"
    assert target.read_bytes() == b"prior"

    repository.complete_with_fenced_effect(
        claim,
        result_code="rebuilt",
        effect=lambda: target.write_bytes(b"current"),
        rollback=lambda: target.write_bytes(b"prior"),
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
            rollback=lambda: backup.replace(target),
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
        monkeypatch.setattr(
            code_map_publication,
            "_fsync_file",
            lambda _path: (_ for _ in ()).throw(OSError("file sync failed")),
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
) -> None:
    """LIFE-R1 / CL-R1: replacement and receipt exclude interleaved claim invalidation."""
    import threading
    import time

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
    effect_entered = threading.Event()
    release_effect = threading.Event()
    writer_finished = threading.Event()
    writer_errors: list[BaseException] = []
    publisher_errors: list[BaseException] = []

    def publish() -> None:
        try:
            repository.complete_with_fenced_effect(
                claim,
                result_code="rebuilt",
                effect=lambda: (
                    target.write_bytes(b"published"),
                    effect_entered.set(),
                    release_effect.wait(timeout=5),
                ),
                rollback=lambda: target.write_bytes(b"prior"),
            )
        except BaseException as error:
            publisher_errors.append(error)

    def compete() -> None:
        try:
            ForgeJobRepository(repository_path).supersede(claim, result_code="competing-writer")
        except BaseException as error:
            writer_errors.append(error)
        finally:
            writer_finished.set()

    publisher = threading.Thread(target=publish)
    publisher.start()
    assert effect_entered.wait(timeout=5)
    competitor = threading.Thread(target=compete)
    competitor.start()
    time.sleep(0.1)
    assert not writer_finished.is_set(), "claim invalidation crossed the fenced publication"
    release_effect.set()
    publisher.join(timeout=5)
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
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.projection-red.sqlite"
    target.write_bytes(b"prior-valid")

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> dict[str, object]:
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
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(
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
    ) -> dict[str, object]:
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


def test_refresh_publication_rejects_builder_that_omits_extracted_relations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill expected inventories derived from the defective staged database itself."""
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-defective-builder"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(
        root,
        "services/demo/owner.py",
        "def callee() -> None: pass\ndef caller() -> None: callee()\n",
    )
    real_insert = index_build.insert_facts

    def omit_relations(connection: sqlite3.Connection, facts: object) -> None:
        edges = getattr(facts, "edges")
        setattr(facts, "edges", [])
        try:
            real_insert(connection, facts)
        finally:
            setattr(facts, "edges", edges)

    monkeypatch.setattr(index_build, "insert_facts", omit_relations)
    with pytest.raises(ForgeJobHandlerError, match="invalid_code_map"):
        refresh_job.build_validate_and_publish_code_map(
            root,
            cache / ".code-map.defective.sqlite",
            cache / "code-map.sqlite",
            claim_guard=lambda: None,
        )


def test_refresh_publication_accepts_exactly_empty_canonical_corpus(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-empty-corpus"
    (root / "services").mkdir(parents=True)
    cache = root / ".cache"
    cache.mkdir()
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


def test_removal_fence_detects_mutation_between_dimensions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    _write(tmp_path, "extensions/commerce/src/consumer.py", "value = 1\n")
    _write(tmp_path, "extensions/commerce/data.json", "{}\n")
    _write(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    original = removal_proof._corpus_generation_fingerprint
    calls = 0

    def mutate_between(root: Path, corpus: list[Path]) -> object:
        nonlocal calls
        calls += 1
        if calls == 3:
            _write(tmp_path, "extensions/commerce/data.json", '{"between": true}\n')
        return original(root, corpus)

    monkeypatch.setattr(removal_proof, "_corpus_generation_fingerprint", mutate_between)
    result = removal_proof.prove_removal(tmp_path, request)
    residual = next(item for item in result.dimensions if item.name == "residual")
    assert residual.status == "fingerprint_changed"
    assert result.outcome == "unresolved"


def test_removal_response_publishes_corpus_generation_fingerprint() -> None:
    from contextunity.forge.workspace import contracts

    fields = contracts.RemovalProofResponse.model_fields
    assert "corpus_fingerprint" in fields


@pytest.mark.parametrize(
    "forbidden",
    [
        {
            "kind": "symbol",
            "value": "legacy.symbol",
            "replacement_selector": "module:replacement.module",
        },
        {
            "kind": "import_path",
            "value": "legacy.module",
            "replacement_selector": "import:replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement_selector": "unknown:replacement",
        },
    ],
)
def test_removal_request_rejects_alias_or_kind_mismatched_replacement_selector(
    forbidden: dict[str, str],
) -> None:
    from contextunity.forge.workspace.contracts import RemovalProofRequest

    with pytest.raises(ValidationError):
        RemovalProofRequest(
            baseline_revision="a" * 40,
            corpus_paths=["extensions/commerce"],
            forbidden=[forbidden],
        )


@pytest.mark.parametrize(
    ("kind", "replacement_selector"),
    [
        ("module_path", "module:../replacement.module"),
        ("module_path", "module:https://example.invalid/replacement"),
        ("symbol", "symbol:replacement/module.Owner"),
        ("import", "import:replacement..module"),
        ("entrypoint", "entrypoint:../replacement"),
        ("config", "config:https://example.invalid/FEATURE_FLAG"),
    ],
)
def test_removal_request_rejects_external_or_traversal_replacement_selector_tokens(
    kind: str,
    replacement_selector: str,
) -> None:
    from contextunity.forge.workspace.contracts import RemovalProofRequest

    with pytest.raises(ValidationError):
        RemovalProofRequest(
            baseline_revision="a" * 40,
            corpus_paths=["extensions/commerce"],
            forbidden=[
                {
                    "kind": kind,
                    "value": "legacy.module.py",
                    "replacement_selector": replacement_selector,
                }
            ],
        )


@pytest.mark.asyncio
async def test_real_fastmcp_exposes_prefix_free_rows_and_derives_selectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import service as workspace_service
    from contextunity.forge.workspace.contracts import RemovalProofRequest, RemovalProofResponse

    captured: list[RemovalProofRequest] = []

    def fake_prove_removal(_root: Path, request: RemovalProofRequest) -> RemovalProofResponse:
        captured.append(request)
        return RemovalProofResponse(
            outcome="unresolved",
            baseline_revision="a" * 40,
            worktree_fingerprint="b" * 64,
            corpus_fingerprint="c" * 64,
            dimensions=[],
            findings=[],
            replacements=[],
            excluded_count=0,
            generated_count=0,
            parse_failed_count=0,
            truncated=False,
        )

    monkeypatch.setattr(
        workspace_service,
        "current_workspace",
        lambda: SimpleNamespace(root=Path(".")),
    )
    monkeypatch.setattr(workspace_service, "prove_removal", fake_prove_removal)

    mcp = FastMCP("cu488-prefix-free-removal")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        await client.call_tool(
            "code_map_prove_removal",
            {
                "baseline_revision": "a" * 40,
                "corpus_paths": ["extensions/commerce"],
                "forbidden": [
                    {
                        "kind": "module_path",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    },
                    {
                        "kind": "symbol",
                        "value": "legacy.module.Owner",
                        "replacement": "replacement.module.Owner",
                    },
                    {
                        "kind": "import",
                        "value": "legacy.module",
                        "replacement": "replacement.module",
                    },
                    {
                        "kind": "entrypoint",
                        "value": "legacy-cli",
                        "replacement": "replacement-cli",
                    },
                    {
                        "kind": "config",
                        "value": "legacy.flag",
                        "replacement": "replacement.flag",
                    },
                ],
            },
        )

    assert len(captured) == 1
    request = captured[0]
    assert request.model_dump()["forbidden"] == [
        {
            "kind": "module_path",
            "value": "legacy.module",
            "replacement_selector": "module:replacement.module",
        },
        {
            "kind": "symbol",
            "value": "legacy.module.Owner",
            "replacement_selector": "symbol:replacement.module.Owner",
        },
        {
            "kind": "import",
            "value": "legacy.module",
            "replacement_selector": "import:replacement.module",
        },
        {
            "kind": "entrypoint",
            "value": "legacy-cli",
            "replacement_selector": "entrypoint:replacement-cli",
        },
        {
            "kind": "config",
            "value": "legacy.flag",
            "replacement_selector": "config:replacement.flag",
        },
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "forbidden",
    [
        {"kind": "module_path", "value": "legacy.module"},
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy/module.py",
            "replacement": "replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "../replacement.module",
        },
        {
            "kind": "module_path",
            "value": "legacy.module.py",
            "replacement": "https://example.invalid/replacement",
        },
    ],
)
async def test_real_fastmcp_rejects_malformed_public_removal_rows(
    forbidden: dict[str, str],
) -> None:
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools

    mcp = FastMCP("cu488-invalid-removal-row")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="forbidden") as captured:
            await client.call_tool(
                "code_map_prove_removal",
                {
                    "baseline_revision": "a" * 40,
                    "corpus_paths": ["extensions/commerce"],
                    "forbidden": [forbidden],
                },
            )
    if "replacement" not in forbidden:
        assert "forbidden.0.module_path.replacement" in str(captured.value)
        assert "Field required" in str(captured.value)
    if forbidden.get("value", "").endswith(".py"):
        assert "forbidden.0.module_path.value" in str(captured.value)
        assert "must omit the `.py` suffix" in str(captured.value)


def test_public_removal_rows_preserve_existing_engine_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from contextunity.forge.workspace import removal_proof
    from contextunity.forge.workspace import service as workspace_service
    from contextunity.forge.workspace.contracts import RemovalProofRequest

    _write(tmp_path, "corpus/README.md", "bounded corpus\n")
    monkeypatch.setattr(
        removal_proof,
        "worktree_fingerprint",
        lambda _root: "f" * 64,
    )
    monkeypatch.setattr(removal_proof, "_baseline_files", lambda _root, _request: {})
    monkeypatch.setattr(
        workspace_service,
        "current_workspace",
        lambda: SimpleNamespace(root=tmp_path),
    )
    existing = RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=["corpus"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    expected = removal_proof.prove_removal(tmp_path, existing)
    actual = workspace_service.code_map_prove_removal(
        baseline_revision="a" * 40,
        corpus_paths=["corpus"],
        forbidden=[
            workspace_service.RemovalModulePathInput(
                kind="module_path",
                value="legacy.module",
                replacement="replacement.module",
            )
        ],
    )

    assert actual == expected


@pytest.mark.parametrize(
    ("kind", "selector"),
    [
        ("module_path", "module:replacement.module"),
        ("symbol", "symbol:replacement.module.Owner"),
        ("import", "import:replacement.module"),
        ("entrypoint", "entrypoint:demo"),
        ("config", "config:FEATURE_FLAG"),
    ],
)
@pytest.mark.parametrize(
    ("mode", "expected_status"),
    [
        ("missing", "unresolved"),
        ("unique", "resolved"),
        ("ambiguous", "ambiguous"),
    ],
)
def test_replacement_selector_resolves_zero_one_or_many_for_every_frozen_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    selector: str,
    mode: str,
    expected_status: str,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    corpus = "extensions/commerce"
    _write(tmp_path, f"{corpus}/README.md", "bounded corpus\n")
    if mode != "missing":
        if kind in {"module_path", "import"}:
            _write(tmp_path, f"{corpus}/src/replacement/module.py", "value = 1\n")
            if mode == "ambiguous":
                _write(tmp_path, f"{corpus}/src/replacement/module/__init__.py", "")
        elif kind == "symbol":
            _write(
                tmp_path,
                f"{corpus}/src/replacement/module.py",
                "class Owner:\n    pass\n",
            )
            if mode == "ambiguous":
                _write(
                    tmp_path,
                    f"{corpus}/alternate/replacement/module.py",
                    "class Owner:\n    pass\n",
                )
        elif kind == "entrypoint":
            _write(
                tmp_path,
                f"{corpus}/pyproject.toml",
                '[project.scripts]\ndemo = "replacement.module:main"\n',
            )
            if mode == "ambiguous":
                _write(
                    tmp_path,
                    f"{corpus}/setup.cfg",
                    "[options.entry_points]\nconsole_scripts =\n    demo = other.module:main\n",
                )
        else:
            _write(tmp_path, f"{corpus}/config/settings.yaml", "FEATURE_FLAG: true\n")
            if mode == "ambiguous":
                _write(tmp_path, f"{corpus}/config/other.yaml", "FEATURE_FLAG: false\n")

    forbidden_value = {
        "module_path": "legacy.module.py",
        "symbol": "legacy.module.Owner",
        "import": "legacy.module",
        "entrypoint": "legacy-demo",
        "config": "LEGACY_FLAG",
    }[kind]
    request = contracts.RemovalProofRequest(
        baseline_revision="a" * 40,
        corpus_paths=[corpus],
        forbidden=[
            {
                "kind": kind,
                "value": forbidden_value,
                "replacement_selector": selector,
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.replacements == [
        contracts.RemovalReplacement(selector=selector, status=expected_status)
    ]


@pytest.mark.parametrize("published_generation", ["current", "stale"])
def test_repository_recovery_reconciles_crash_after_physical_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    published_generation: str,
) -> None:

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-crash"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def owner() -> None: pass\n")
    target = cache / "code-map.sqlite"
    staged = cache / "staged.sqlite"
    index_builder.build(root, target, force=True)
    _write(root, "services/demo/owner.py", "def owner_after_crash() -> None: pass\n")
    index_builder.build(root, staged, force=True)
    if published_generation == "stale":
        _write(root, "services/demo/owner.py", "def owner_latest() -> None: pass\n")

    repository_path = cache / "jobs.sqlite3"
    repository = ForgeJobRepository(repository_path)
    queued = repository.enqueue(
        workspace_id="workspace-crash",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-crash",
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id="workspace-crash", owner="worker-crash")
    assert claim is not None and claim["job_id"] == queued["job_id"]

    crash_request = cache / "crash-after-replace.json"
    crash_request.write_text(
        json.dumps(
            {
                "mode": "after-replace",
                "database": str(repository_path),
                "claim": claim,
                "source": str(staged),
                "target": str(target),
            }
        ),
        encoding="utf-8",
    )
    process = _run_code_map_crash_subprocess(crash_request)
    assert process.returncode == 91, process.stdout + process.stderr
    assert index_builder.is_current(root, target) is (published_generation == "current")
    status = repository.status(workspace_id="workspace-crash", job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"
    assert repository.recover_interrupted(workspace_id="workspace-crash") == 1
    recovered = repository.claim(workspace_id="workspace-crash", owner="worker-recovered")
    assert recovered is not None
    build_calls = 0
    real_build = refresh_job.index_builder.build

    def counted_build(*args: object, **kwargs: object) -> dict[str, object]:
        nonlocal build_calls
        build_calls += 1
        return real_build(*args, **kwargs)

    monkeypatch.setattr(refresh_job.index_builder, "build", counted_build)
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    workspace = LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=cache,
        workspace_id="workspace-crash",
    )
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(handler(recovered))
    status = repository.status(workspace_id="workspace-crash", job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == (
        "recovered_current" if published_generation == "current" else "rebuilt"
    )
    assert build_calls == 1
    assert index_builder.is_current(root, target)


def test_repository_recovery_rebuilds_semantic_shell_missing_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill recovery that trusts current metadata after FTS and relations are erased."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-recovery-shell"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    cache.chmod(0o700)
    _write(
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
    asyncio.run(handler(recovered))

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
@pytest.mark.parametrize("failure_mode", ["terminal-row", "event", "prune"])
async def test_refresh_handler_compensates_post_effect_sqlite_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: str,
) -> None:
    """A durable-record failure after replacement restores the prior readable target."""
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / f"workspace-{failure_mode}"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    cache.chmod(0o700)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    _write(root, source, "def unpublished_generation() -> None: pass\n")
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
    if failure_mode == "terminal-row":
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
    assert target.read_bytes() == prior
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        schema_version = connection.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        ).fetchone()
        assert schema_version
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
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-commit"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    cache.chmod(0o700)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    _write(root, source, "def unpublished_generation() -> None: pass\n")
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
        def __exit__(self, *args: object) -> bool | None:
            if effect_completed[0] and fail_commit[0] and args[0] is None:
                fail_commit[0] = False
                self.rollback()
                raise sqlite3.OperationalError("simulated terminal commit failure")
            return super().__exit__(*args)  # type: ignore[arg-type]

    def failing_connect(database: object, **kwargs: object) -> sqlite3.Connection:
        if Path(str(database)).resolve() == repository.database:
            return original_connect(database, factory=CommitFailingConnection, **kwargs)  # type: ignore[arg-type]
        return original_connect(database, **kwargs)  # type: ignore[arg-type]

    def mark_effect_completed(self: Path, destination: str | Path) -> Path:
        result = original_replace(self, destination)
        if self.name.startswith(".code-map.") and Path(destination) == target:
            effect_completed[0] = True
        return result

    monkeypatch.setattr(repository_storage.sqlite3, "connect", failing_connect)
    monkeypatch.setattr(Path, "replace", mark_effect_completed)
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(
        code_map_publication, "_fsync_file", lambda path: syncs.append(("file", path.name))
    )
    monkeypatch.setattr(
        code_map_publication,
        "fsync_directory",
        lambda path: syncs.append(("directory", path.name)),
    )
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
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-handler-dual-failure"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    _write(root, source, "def candidate_generation() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-handler-dual-failure")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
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
    original_event = repository._event
    surfaced: list[BaseException] = []
    receipt_failed = False

    def reject_success_receipt(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: str,
        now: float,
        **kwargs: object,
    ) -> None:
        nonlocal receipt_failed
        if state == "succeeded":
            receipt_failed = True
            raise sqlite3.OperationalError("primary receipt failed")
        original_event(connection, row, state, now, **kwargs)

    real_sync_file = code_map_publication._fsync_file

    def reject_restored_target_sync(path: Path) -> None:
        if receipt_failed and path == target:
            raise OSError("rollback replace failed")
        real_sync_file(path)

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
    monkeypatch.setattr(repository, "_event", reject_success_receipt)
    monkeypatch.setattr(repository, "fail", capture_failure)
    monkeypatch.setattr(code_map_publication, "_fsync_file", reject_restored_target_sync)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    assert len(surfaced) == 1 and isinstance(surfaced[0], BaseExceptionGroup)
    assert [str(error) for error in surfaced[0].exceptions] == [
        "primary receipt failed",
        "rollback replace failed",
    ]
    assert backup.read_bytes() == prior
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "queued"


def test_refresh_restart_after_sigkill_before_atomic_replace_keeps_prior_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import signal

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-sigkill"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    _write(root, source, "def refreshed_generation() -> None: pass\n")
    workspace = LocalWorkspace(
        root=root,
        workspace_root=root,
        cache_dir=cache,
        workspace_id="workspace-sigkill",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-sigkill")
    assert claim is not None and claim["job_id"] == queued["job_id"]

    crash_request = cache / "crash-before-replace.json"
    crash_request.write_text(
        json.dumps(
            {
                "mode": "before-replace",
                "database": str(repository.database),
                "claim": claim,
                "root": str(root),
                "cache": str(cache),
                "target": str(target),
                "workspace_id": workspace.workspace_id,
            }
        ),
        encoding="utf-8",
    )
    process = _run_code_map_crash_subprocess(crash_request)
    assert process.returncode == -signal.SIGKILL, process.stdout + process.stderr
    assert target.read_bytes() == prior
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
    assert repository.recover_interrupted(workspace_id=workspace.workspace_id) == 1
    recovered = repository.claim(workspace_id=workspace.workspace_id, owner="worker-restarted")
    assert recovered is not None and recovered["job_id"] == claim["job_id"]

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(handler(recovered))

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert index_builder.is_current(root, target)
    assert list(cache.glob(".code-map.*.sqlite")) == []


@pytest.mark.asyncio
async def test_refresh_fsyncs_staged_database_and_namespace_before_success_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-durable-receipt"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    _write(root, source, "def refreshed_generation() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-durable-receipt")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-durable-receipt")
    assert claim is not None
    syncs: list[tuple[str, str]] = []
    receipt_syncs: list[tuple[str, str]] = []
    original_event = repository._event

    def observe_success_receipt(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: str,
        now: float,
        **kwargs: object,
    ) -> None:
        if state == "succeeded":
            receipt_syncs.extend(syncs)
        original_event(connection, row, state, now, **kwargs)

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(
        code_map_publication, "_fsync_file", lambda path: syncs.append(("file", path.name))
    )
    monkeypatch.setattr(
        code_map_publication,
        "fsync_directory",
        lambda path: syncs.append(("directory", path.name)),
    )
    monkeypatch.setattr(repository, "_event", observe_success_receipt)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    assert receipt_syncs[0][0] == "file"
    assert receipt_syncs[0][1].startswith(".code-map.")
    assert [kind for kind, _name in receipt_syncs] == ["file", "directory", "directory"]
    assert [kind for kind, _name in syncs] == ["file", "directory", "directory", "directory"]
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"


@pytest.mark.asyncio
async def test_refresh_durably_deletes_unreceipted_first_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-delete-rollback"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    cache.chmod(0o700)
    _write(root, "services/demo/owner.py", "def generation() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-delete-rollback")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-delete-rollback")
    assert claim is not None
    syncs: list[tuple[str, str]] = []
    original_event = repository._event

    def reject_success_receipt(
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        state: str,
        now: float,
        **kwargs: object,
    ) -> None:
        if state == "succeeded":
            raise sqlite3.OperationalError("reject durable receipt")
        original_event(connection, row, state, now, **kwargs)

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(
        code_map_publication, "_fsync_file", lambda path: syncs.append(("file", path.name))
    )
    monkeypatch.setattr(
        code_map_publication,
        "fsync_directory",
        lambda path: syncs.append(("directory", path.name)),
    )
    monkeypatch.setattr(repository, "_event", reject_success_receipt)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None

    await handler(claim)

    assert syncs[0][0] == "file" and syncs[0][1].startswith(".code-map.")
    assert [kind for kind, _name in syncs] == ["file", "directory", "directory"]
    assert not (cache / "code-map.sqlite").exists()
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "queued"


def test_refresh_recovers_after_crash_following_durable_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-durable-crash"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    source = "services/demo/owner.py"
    _write(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    _write(root, source, "def refreshed_generation() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-durable-crash")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-durable-crash")
    assert claim is not None

    crash_request = cache / "crash-after-publish-directory-sync.json"
    crash_request.write_text(
        json.dumps(
            {
                "mode": "after-publish-directory-sync",
                "database": str(repository.database),
                "claim": claim,
                "root": str(root),
                "cache": str(cache),
                "target": str(target),
                "workspace_id": workspace.workspace_id,
            }
        ),
        encoding="utf-8",
    )
    process = _run_code_map_crash_subprocess(crash_request)
    assert process.returncode == 92, process.stdout + process.stderr
    assert index_builder.is_current(root, target)
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"

    assert repository.recover_interrupted(workspace_id=workspace.workspace_id) == 1
    recovered = repository.claim(workspace_id=workspace.workspace_id, owner="worker-recovered")
    assert recovered is not None
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(handler(recovered))

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == "rebuilt"


def test_git_removal_dimension_supports_every_declaration_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    _write(tmp_path, "src/pkg/legacy.py", "def removed() -> None: pass\n")
    _write(tmp_path, "src/pkg/replacement.py", "def kept() -> None: pass\n")
    _write(tmp_path, "src/consumer.py", "import pkg.legacy\n")
    _write(
        tmp_path,
        "src/pyproject.toml",
        '[project]\nname = "demo"\n[project.scripts]\nlegacy-cli = "pkg.legacy:removed"\n'
        'new-cli = "pkg.replacement:kept"\n',
    )
    _write(tmp_path, "src/settings.yaml", "legacy_key: true\nnew_key: true\n")
    git = _seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head

    _write(tmp_path, "src/pkg/legacy.py", "value = 1\n")
    _write(tmp_path, "src/consumer.py", "import pkg.replacement\n")
    _write(
        tmp_path,
        "src/pyproject.toml",
        '[project]\nname = "demo"\n[project.scripts]\nnew-cli = "pkg.replacement:kept"\n',
    )
    _write(tmp_path, "src/settings.yaml", "new_key: true\n")

    cases = (
        ("symbol", "pkg.legacy.removed", "symbol:pkg.replacement.kept"),
        ("import", "pkg.legacy", "import:pkg.replacement"),
        ("entrypoint", "legacy-cli", "entrypoint:new-cli"),
        ("config", "legacy_key", "config:new_key"),
    )
    for kind, value, replacement in cases:
        request = contracts.RemovalProofRequest(
            baseline_revision=baseline,
            corpus_paths=["src"],
            forbidden=[{"kind": kind, "value": value, "replacement_selector": replacement}],
        )
        result = removal_proof.prove_removal(tmp_path, request)
        assert result.outcome == "static_absence_proven", (kind, result.model_dump())
        assert all(item.status == "passed" for item in result.dimensions)


@pytest.mark.parametrize("malformed_generation", ["baseline", "current"])
@pytest.mark.parametrize("declaration_format", ["pyproject.toml", "setup.cfg"])
def test_entrypoint_removal_proof_fails_closed_on_malformed_declaration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    malformed_generation: str,
    declaration_format: str,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    _write(
        tmp_path,
        "src/pyproject.toml",
        '[project.scripts]\nlegacy-cli = "pkg.legacy:main"\nnew-cli = "pkg.new:main"\n',
    )
    broken_relative = f"src/broken/{declaration_format}"
    malformed = (
        "[project.scripts\n"
        if declaration_format == "pyproject.toml"
        else "[options.entry_points\n"
    )
    if malformed_generation == "baseline":
        _write(tmp_path, broken_relative, malformed)
    git = _seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    _write(
        tmp_path,
        "src/pyproject.toml",
        '[project.scripts]\nnew-cli = "pkg.new:main"\n',
    )
    broken = tmp_path / broken_relative
    if malformed_generation == "baseline":
        broken.unlink()
    else:
        _write(tmp_path, broken_relative, malformed)

    result = removal_proof.prove_removal(
        tmp_path,
        contracts.RemovalProofRequest(
            baseline_revision=baseline,
            corpus_paths=["src"],
            forbidden=[
                {
                    "kind": "entrypoint",
                    "value": "legacy-cli",
                    "replacement_selector": "entrypoint:new-cli",
                }
            ],
        ),
    )

    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count > 0


def test_removal_admitted_read_rejects_file_growth(tmp_path: Path) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    source = tmp_path / "src/settings.yaml"
    _write(tmp_path, "src/settings.yaml", "key: value\n")
    inventory = removal_proof._scan_files(tmp_path, [tmp_path / "src"])
    source.write_text("key: value\nextra: growth\n", encoding="utf-8")

    assert removal_proof._read_admitted(inventory, source) is None
    assert inventory.parse_failed == 1


def test_removal_dimensions_consume_one_snapshot_across_same_size_aba_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removal_proof = importlib.import_module("contextunity.forge.workspace.removal_proof")
    contracts = importlib.import_module("contextunity.forge.workspace.contracts")
    source = tmp_path / "src/settings.txt"
    forbidden = "legacy_key"
    original_contents = f"{forbidden}\n"
    clean_contents = "clean_key!\n"
    assert len(original_contents) == len(clean_contents)
    _write(tmp_path, "src/settings.txt", original_contents)
    _write(tmp_path, "src/replacement/module/__init__.py", "")
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", lambda _root: "f" * 64)
    real_fingerprint = removal_proof._corpus_generation_fingerprint
    calls = 0

    def interleave(root: Path, paths: list[Path]) -> object:
        nonlocal calls
        calls += 1
        if calls == 2:
            source.write_text(original_contents, encoding="utf-8")
        result = real_fingerprint(root, paths)
        if calls == 1:
            source.write_text(clean_contents, encoding="utf-8")
        return result

    monkeypatch.setattr(removal_proof, "_corpus_generation_fingerprint", interleave)
    result = removal_proof.prove_removal(
        tmp_path,
        contracts.RemovalProofRequest(
            baseline_revision="a" * 40,
            corpus_paths=["src"],
            forbidden=[
                {
                    "kind": "module_path",
                    "value": forbidden,
                    "replacement_selector": "module:replacement.module",
                }
            ],
        ),
    )

    assert result.outcome != "static_absence_proven"
    assert any(item.dimension == "residual" for item in result.findings)


@pytest.mark.asyncio
async def test_worker_reconciles_terminal_artifact_after_post_success_cleanup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.worker import run_worker_once
    from contextunity.forge.workspace.code_map import refresh_job
    from contextunity.forge.workspace.identity import LocalWorkspace

    root = tmp_path / "workspace-terminal-cleanup"
    cache = root / ".cache"
    cache.mkdir(parents=True)
    _write(root, "services/demo/owner.py", "def prior() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    _write(root, "services/demo/owner.py", "def current() -> None: pass\n")
    workspace = LocalWorkspace(root, root, cache, "workspace-terminal-cleanup")
    repository = ForgeJobRepository(cache / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=refresh_job.desired_code_map_revision(root),
        payload={},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-cleanup")
    assert claim is not None
    backup = cache / f".code-map.{claim['job_id']}.previous.sqlite"
    real_unlink = code_map_publication.durably_unlink

    def fail_terminal_cleanup(path: Path) -> None:
        status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
        if path == backup and status["state"] == "succeeded":
            raise OSError("post-success cleanup failed")
        real_unlink(path)

    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    monkeypatch.setattr(code_map_publication, "durably_unlink", fail_terminal_cleanup)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    await handler(claim)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status["state"] == "succeeded"
    assert backup.exists()
    monkeypatch.setattr(code_map_publication, "durably_unlink", real_unlink)
    worked = await run_worker_once(
        job_repository=repository,
        job_workspace=workspace,
        job_registry=registry,
        job_owner="worker-reconcile",
    )
    assert worked is False
    assert not backup.exists()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--code-map-crash-scenario":
        _run_code_map_crash_scenario(Path(sys.argv[2]))
    raise SystemExit("expected --code-map-crash-scenario REQUEST_PATH")
