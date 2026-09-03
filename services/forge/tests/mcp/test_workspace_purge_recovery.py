"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

import pytest
from support.workspace_mcp_fixtures import (
    completed_orphan_purge_target,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_workspace_purge_rejects_a_mismatched_deterministic_tombstone(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    manifest = tombstone / "workspace-manifest.json"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["root"] = str(workspace.parent / "mismatched-root")
    manifest.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    manifest.chmod(0o600)

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert (orphan.cache_dir / "forge-jobs.sqlite3").is_file()
    assert tombstone.is_dir()


@pytest.mark.parametrize("interruption", ["cancelled", "deadline"])
def test_workspace_purge_tombstone_cleanup_stops_before_destructive_effects(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, interruption: str
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_request_interrupted"):
        if interruption == "cancelled":
            workspace_purge_finalization.finalize_workspace_purge(
                target,
                cache_parent=orphan.cache_dir.parent,
                job_id=job_id,
                cancelled=lambda: True,
            )
        else:
            workspace_purge_finalization.finalize_workspace_purge(
                target,
                cache_parent=orphan.cache_dir.parent,
                job_id=job_id,
                deadline=time.monotonic() - 1,
            )

    assert tombstone.is_dir()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    assert (tombstone / "workspace-manifest.json").is_file()
    assert (tombstone / ".workspace-instance").is_file()


@pytest.mark.parametrize("mutation", ["token-hash", "job-authority", "plan-digest"])
def test_workspace_purge_rejects_mismatched_tombstone_authority_without_unlinking(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    exact_tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    tombstone = (
        orphan.cache_dir.parent / f".{orphan.workspace_id}.wrong-token-hash.purging"
        if mutation == "token-hash"
        else exact_tombstone
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    if mutation == "plan-digest":
        with sqlite3.connect(tombstone / "forge-jobs.sqlite3") as connection:
            connection.execute(
                "UPDATE forge_jobs SET plan_digest=? WHERE job_id=?",
                ("f" * 64, job_id),
            )
            connection.commit()

    with pytest.raises(ForgeJobHandlerError, match="workspace_purge_recovery_conflict"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=str(uuid4()) if mutation == "job-authority" else job_id,
        )

    assert tombstone.is_dir()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    assert (orphan.cache_dir / "forge-jobs.sqlite3").is_file()


def test_workspace_purge_resumes_after_manifest_unlink_before_final_jobs_authority(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    unlink_regular = workspace_purge_finalization.unlink_regular

    def crash_after_manifest_unlink(directory: int, name: str) -> None:
        unlink_regular(directory, name)
        if name == "workspace-manifest.json":
            raise ForgeJobHandlerError("after_manifest_unlink", retryable=True)

    monkeypatch.setattr(workspace_purge_finalization, "unlink_regular", crash_after_manifest_unlink)
    with pytest.raises(ForgeJobHandlerError, match="after_manifest_unlink"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert tombstone.is_dir()
    assert not (tombstone / "workspace-manifest.json").exists()
    assert (tombstone / "forge-jobs.sqlite3").is_file()
    (tombstone / ".code-map-snapshots").mkdir(mode=0o700)
    monkeypatch.setattr(workspace_purge_finalization, "unlink_regular", unlink_regular)
    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
    )
    assert not tombstone.exists()


def test_workspace_purge_preserves_nonempty_owned_snapshot_cache(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted snapshot does not broaden purge's destructive write set."""
    from contextunity.forge.jobs import workspace_purge_finalization
    from contextunity.forge.jobs.errors import ForgeJobHandlerError

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    orphan.cache_dir.rename(tombstone)
    snapshot_cache = tombstone / ".code-map-snapshots"
    snapshot_cache.mkdir(mode=0o700)
    retained = snapshot_cache / "interrupted-snapshot"
    retained.write_text("preserve", encoding="utf-8")
    retained.chmod(0o600)

    with pytest.raises(ForgeJobHandlerError, match="workspace_store_cleanup_failed"):
        workspace_purge_finalization.finalize_workspace_purge(
            target,
            cache_parent=orphan.cache_dir.parent,
            job_id=job_id,
        )

    assert tombstone.is_dir()
    assert retained.read_text(encoding="utf-8") == "preserve"


def test_workspace_purge_finishes_after_final_authority_unlink_despite_cancellation(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import workspace_purge_finalization

    orphan, target, job_id = completed_orphan_purge_target(workspace, monkeypatch)
    tombstone = orphan.cache_dir.parent / (
        f".{orphan.workspace_id}.{hashlib.sha256(orphan.instance_token.encode()).hexdigest()[:24]}.purging"
    )
    shutil.copytree(orphan.cache_dir, tombstone)
    unlink_regular = workspace_purge_finalization.unlink_regular
    cancelled = False

    def cancel_after_jobs_database_unlink(directory: int, name: str) -> None:
        nonlocal cancelled
        unlink_regular(directory, name)
        if name == "forge-jobs.sqlite3":
            cancelled = True

    monkeypatch.setattr(
        workspace_purge_finalization, "unlink_regular", cancel_after_jobs_database_unlink
    )
    workspace_purge_finalization.finalize_workspace_purge(
        target,
        cache_parent=orphan.cache_dir.parent,
        job_id=job_id,
        cancelled=lambda: cancelled,
    )

    assert not tombstone.exists()
