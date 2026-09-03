from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from support.code_map_crash_scenario import (
    run_code_map_crash_subprocess,
    run_code_map_handler,
)
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.code_map import (
    code_map_publication,
    index_builder,
)
from contextunity.forge.workspace.identity import LocalWorkspace


def test_refresh_restart_after_sigkill_before_atomic_replace_keeps_prior_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import signal

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-sigkill"
    cache = secure_cache_directory(root / ".cache")
    source = "services/demo/owner.py"
    write_test_file(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    prior = target.read_bytes()
    write_test_file(root, source, "def refreshed_generation() -> None: pass\n")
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
    process = run_code_map_crash_subprocess(crash_request)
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
    asyncio.run(run_code_map_handler(handler, recovered))

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert index_builder.is_current(root, target)
    assert list(cache.glob(".code-map.*.sqlite")) == []


def test_refresh_recovers_after_crash_following_durable_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job

    root = tmp_path / "workspace-durable-crash"
    cache = secure_cache_directory(root / ".cache")
    source = "services/demo/owner.py"
    write_test_file(root, source, "def prior_generation() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    write_test_file(root, source, "def refreshed_generation() -> None: pass\n")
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
    process = run_code_map_crash_subprocess(crash_request)
    assert process.returncode == 92, process.stdout + process.stderr
    assert index_builder.is_current(root, target)
    backup = cache / f".code-map.{claim['job_id']}.previous.sqlite"
    published_target = target.read_bytes()
    published_backup = backup.read_bytes()
    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "running"

    assert repository.recover_interrupted(workspace_id=workspace.workspace_id) == 1
    recovered = repository.claim(workspace_id=workspace.workspace_id, owner="worker-recovered")
    assert recovered is not None and recovered["attempt"] == 2
    monkeypatch.setattr(refresh_job, "require_local_mcp_write_contract", lambda: None)
    registry = ForgeJobRegistry()
    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(run_code_map_handler(handler, recovered))

    status = repository.status(workspace_id=workspace.workspace_id, job_id=claim["job_id"])
    assert status is not None and status["state"] == "succeeded"
    assert status["result_code"] == "recovered_current"
    assert target.read_bytes() == published_target
    assert backup.read_bytes() == published_backup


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

    root = tmp_path / "workspace-terminal-cleanup"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/owner.py", "def prior() -> None: pass\n")
    target = cache / "code-map.sqlite"
    index_builder.build(root, target, force=True)
    write_test_file(root, "services/demo/owner.py", "def current() -> None: pass\n")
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
