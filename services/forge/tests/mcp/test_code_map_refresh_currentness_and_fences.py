from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from support.canonical_git import CanonicalGit
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.contracts import ClaimedJob
from contextunity.forge.workspace.code_map import index_build, index_builder
from contextunity.forge.workspace.code_map.index_types import JsonObject
from contextunity.forge.workspace.source_snapshot import SourceSnapshot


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
    cache = secure_cache_directory(root / ".cache")
    source_path = "services/demo/owner.py"
    write_test_file(root, source_path, "def before_publication() -> None: pass\n")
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
        write_test_file(root, source_path, "def changed_before_effect() -> None: pass\n")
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
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def current() -> None: pass\n")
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
        ) -> JsonObject:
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
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def current() -> None: pass\n")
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
    cache = secure_cache_directory(root / ".cache")
    source_path = "services/demo/owner.py"
    source_a = "def revision_a() -> None: pass\n"
    source_b = "def revision_b() -> None: pass\n"
    write_test_file(root, source_path, source_a)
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
        write_test_file(root, source_path, source_b)
        with real_snapshot(
            snapshot_root,
            relative_paths,
            cache_dir=cache_dir,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        ) as snapshot:
            write_test_file(root, source_path, source_a)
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
