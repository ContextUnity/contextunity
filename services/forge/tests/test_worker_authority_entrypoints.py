"""Entrypoint-owned worker fences for destructive maintenance regressions."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from support.worker_authority_harness import (
    mcp_owned_worker,
    read_embedding_observation,
    standalone_worker,
    wait_for_live_worker_lock,
    wait_for_released_worker_lock,
)


def test_reset_rejects_a_live_standalone_worker_entrypoint_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.cli.local import mcp_reset

    from contextunity.forge.jobs.repository import ForgeJobRepository
    brain = tmp_path / "brain.sqlite3"
    brain.write_bytes(b"brain")
    with standalone_worker(tmp_path / "cache") as (workspace, process, job_id):
        lock = workspace.cache_dir / "forge-jobs-worker.lock"
        lock_snapshot = wait_for_live_worker_lock(lock, process)
        assert lock_snapshot.owner is not None
        assert lock_snapshot.owner["contract"] == "standalone"
        assert lock_snapshot.owner["pid"] == process.pid
        assert lock_snapshot.owner["schema"] == 1
        assert lock_snapshot.mode == 0o600
        jobs = workspace.cache_dir / "forge-jobs.sqlite3"
        before = {
            path: path.read_bytes() if path.exists() else None
            for path in (
                jobs,
                jobs.with_name(f"{jobs.name}-wal"),
                jobs.with_name(f"{jobs.name}-shm"),
                brain,
            )
        }
        monkeypatch.setattr(mcp_reset, "resolve_job_workspace", lambda: workspace)
        monkeypatch.setattr(
            mcp_reset,
            "get_cli_config",
            lambda: type(
                "Config",
                (),
                {
                    "forge": type(
                        "Forge",
                        (),
                        {
                            "mcp_brain_sqlite_path": brain,
                            "mcp_brain_runtime_dir": tmp_path / "runtime",
                        },
                    )()
                },
            )(),
        )
        monkeypatch.setattr(mcp_reset, "local_mcp_brain_url", lambda: "127.0.0.1:50151")
        with pytest.raises(RuntimeError, match="Forge jobs worker"):
            mcp_reset.reset_local_mcp_state(confirmed=True)

        assert (
            wait_for_live_worker_lock(lock, process)
            == lock_snapshot
        )
        assert {path: path.read_bytes() if path.exists() else None for path in before} == before
        assert ForgeJobRepository(jobs).status(
            workspace_id=workspace.workspace_id, job_id=job_id
        )["state"] == "queued"
@pytest.mark.parametrize("ignore_term", [False, True], ids=["term", "forced-kill"])
def test_orphan_purge_rejects_a_live_mcp_owned_worker_entrypoint_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignore_term: bool
) -> None:
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.jobs.repository_purge_inventory import (
        workspace_purge_tombstone_name,
    )
    from contextunity.forge.workspace import worktree_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
    from contextunity.forge.workspace.worktree_discovery import DiscoveredWorkspace

    with mcp_owned_worker(
        tmp_path / "cache", tmp_path / "runtime", ignore_term=ignore_term
    ) as (
        workspace,
        process,
        worker_contract,
        job_id,
        embedding_started,
        embedding_observation,
    ):
        lock = workspace.cache_dir / "forge-jobs-worker.lock"
        lock_snapshot = wait_for_live_worker_lock(
            lock,
            process,
            embedding_hold=embedding_started,
        )
        assert lock_snapshot.owner is not None
        assert lock_snapshot.owner["contract"] == worker_contract
        assert lock_snapshot.owner["pid"] == process.pid
        assert lock_snapshot.owner["schema"] == 1
        assert lock_snapshot.mode == 0o600
        assert embedding_started.exists()
        assert read_embedding_observation(embedding_observation) == {
            "authorization_scheme": "Bearer",
            "capability": {"reason_code": "test_transport", "status": "unavailable"},
            "tenant_id": "_doc",
        }
        jobs = workspace.cache_dir / "forge-jobs.sqlite3"
        tombstone = workspace.cache_dir / workspace_purge_tombstone_name(
            workspace_id=workspace.workspace_id, instance_token="orphan-instance"
        )
        before = {
            path: path.read_bytes() if path.exists() else None
            for path in (
                jobs,
                jobs.with_name(f"{jobs.name}-wal"),
                jobs.with_name(f"{jobs.name}-shm"),
                lock,
                tombstone,
            )
        }
        record = DiscoveredWorkspace(
            workspace_id=workspace.workspace_id,
            root=tmp_path / "orphan-root",
            common_dir=tmp_path,
            instance_token="orphan-instance",
            state="orphaned",
            cache_dir=workspace.cache_dir,
        )
        def no_recovery(_cache_parent: Path, _workspace_id: str) -> None:
            return None
        monkeypatch.setattr(worktree_service, "_purge_effect_guard", lambda: None)
        monkeypatch.setattr(
            worktree_service, "discover_workspace_purge_finalization", no_recovery
        )
        monkeypatch.setattr(
            worktree_service, "require_local_mcp_write_contract", lambda: None
        )
        monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: (record,))
        with pytest.raises(LocalEvidenceUnavailableError, match="worker"):
            worktree_service.worktree(action="purge", workspace_id=workspace.workspace_id)

        assert (
            wait_for_live_worker_lock(lock, process)
            == lock_snapshot
        )
        assert {
            path: path.read_bytes() if path.exists() else None for path in before
        } == before
        assert ForgeJobRepository(jobs).status(
            workspace_id=workspace.workspace_id, job_id=job_id
        )["state"] == "queued"
        process.terminate()
        if ignore_term:
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=0.1)
            assert (
                wait_for_live_worker_lock(
                    lock,
                    process,
                )
                == lock_snapshot
            )
            assert wait_for_released_worker_lock(lock).state == "present_held"
            process.kill()
            assert process.wait(timeout=15) is not None
        else:
            assert process.wait(timeout=15) is not None
        released = wait_for_released_worker_lock(lock)
        assert lock.exists()
        assert released.state == "present_released"
