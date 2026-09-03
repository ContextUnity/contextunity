"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pytest
from support.canonical_git import CanonicalGit

from contextunity.forge.config import ForgeConfig, reset_config
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.jobs.workspace_purge_execution import AdmittedOrphanWorkspace
from contextunity.forge.workspace import (
    checkpoint_admission,
)
from contextunity.forge.workspace.contracts import (
    SessionCheckpointReceipt,
)
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.identity import LocalWorkspace
from contextunity.forge.workspace.worktree_contracts import WorktreeInitResponse


class _WorkspaceTools(Protocol):
    def current_workspace(self) -> LocalWorkspace: ...


@dataclass(frozen=True)
class PersistedWorktreeSnapshots:
    """Two public worktree initializations with independently persisted Code Maps."""

    base: LocalWorkspace
    other: LocalWorkspace
    base_workspace_id: str
    other_workspace_id: str


def run_git(root: Path, *args: str) -> None:
    CanonicalGit.at(root).setup(*args)


def workspace_config(root: Path) -> ForgeConfig:
    """Create the public Forge configuration for an isolated workspace."""
    return ForgeConfig(
        monorepo_root=str(root),
        workspace_root=str(root.parent),
        local_evidence_cache_root=str(root.parent / ".cache"),
        mcp_runtime_dir=str(root.parent / "runtime"),
    )


def secure_cache_directory(path: Path) -> Path:
    """Create one owner-only cache directory for ordinary workspace fixtures."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path


def configure_workspace_environment(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the public Forge environment for one isolated workspace."""
    paths = {
        "MONOREPO_ROOT": root,
        "FORGE_WORKSPACE_ROOT": root.parent,
        "FORGE_WORKSPACE_CACHE_ROOT": root.parent / ".cache",
        "CU_FORGE_MCP_RUNTIME_DIR": root.parent / "runtime",
    }
    for name, path in paths.items():
        monkeypatch.setenv(name, str(path))
    reset_config()


def _run_real_git(root: Path, *args: str) -> None:
    """Run Git without inheriting an unrelated repository selection."""
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in {"GIT_DIR", "GIT_WORK_TREE"}
    }
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        env=environment,
        text=True,
    )


def create_linked_worktree(root: Path, linked: Path) -> None:
    """Create one detached real-Git sibling for a persisted worktree snapshot test."""
    _run_real_git(root, "worktree", "add", "--detach", str(linked), "HEAD")


def initialize_persisted_worktree_snapshots(
    primary: Path, linked: Path, monkeypatch: pytest.MonkeyPatch
) -> PersistedWorktreeSnapshots:
    """Initialize and index two real sibling worktrees through public Forge actions."""
    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.code_map import index_builder

    base_initialized = service.worktree(action="init")
    other_initialized = service.worktree(action="init", path=str(linked))
    assert isinstance(base_initialized, WorktreeInitResponse)
    assert isinstance(other_initialized, WorktreeInitResponse)
    base = service.current_workspace()
    index_builder.build(base.root, base.cache_dir / "code-map.sqlite", force=True)
    configure_workspace_environment(linked, monkeypatch)
    other = service.current_workspace()
    index_builder.build(other.root, other.cache_dir / "code-map.sqlite", force=True)
    configure_workspace_environment(primary, monkeypatch)
    return PersistedWorktreeSnapshots(
        base=base,
        other=other,
        base_workspace_id=base_initialized.worktree.workspace_id,
        other_workspace_id=other_initialized.worktree.workspace_id,
    )


@pytest.fixture
def isolated_git_worktrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[Path, Path], None, None]:
    """Configure Forge against a committed repository with one linked worktree."""
    primary = tmp_path / "primary"
    primary.mkdir()
    (primary / "README.md").write_text("# isolated Forge workspace\n", encoding="utf-8")
    _run_real_git(primary, "init", "--quiet")
    _run_real_git(primary, "config", "user.email", "tests@example.invalid")
    _run_real_git(primary, "config", "user.name", "ContextUnity tests")
    _run_real_git(primary, "add", "README.md")
    _run_real_git(primary, "commit", "--quiet", "-m", "initial")
    linked = tmp_path / "linked"
    _run_real_git(primary, "worktree", "add", "--detach", str(linked), "HEAD")
    configure_workspace_environment(primary, monkeypatch)
    try:
        yield primary, linked
    finally:
        reset_config()


def same_common_dir_git(roots: tuple[Path, ...], common_dir: Path) -> Callable[..., bytes]:
    """Return the fixed Git answers needed to exercise portable sibling discovery."""
    canonical_roots = tuple(root.resolve() for root in roots)

    def run(path: Path, *args: str, **_kwargs: object) -> bytes:
        root = Path(path).resolve()
        if args == ("worktree", "list", "--porcelain", "-z"):
            if root not in {*canonical_roots, common_dir.resolve()}:
                raise LocalEvidenceUnavailableError("foreign discovery root")
            return b"".join(
                b"worktree " + str(item).encode() + b"\0HEAD " + b"0" * 40 + b"\0\0"
                for item in canonical_roots
            )
        if root not in canonical_roots:
            raise LocalEvidenceUnavailableError("foreign worktree root")
        if args == ("rev-parse", "--show-toplevel"):
            return f"{root}\n".encode()
        if args == ("rev-parse", "--git-common-dir"):
            return f"{common_dir}\n".encode()
        if args == ("rev-parse", "HEAD"):
            return b"0" * 40 + b"\n"
        if args[:3] == ("diff", "--name-only", "-z") or args[:2] == (
            "ls-files",
            "--others",
        ):
            return b""
        raise AssertionError(f"unexpected fixed Git argv: {args}")

    return run


def build_code_map_for_test(tools: _WorkspaceTools) -> Path:
    from contextunity.forge.workspace.code_map import index_builder

    workspace = tools.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(workspace.root, database, force=False)
    return database


def create_purge_inventory(workspace: LocalWorkspace) -> None:
    """Model the initialized jobs inventory required before orphan cleanup."""
    from contextunity.forge.jobs.repository import ForgeJobRepository

    ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")


def completed_orphan_purge_target(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[LocalWorkspace, AdmittedOrphanWorkspace, str]:
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace,), workspace / ".git"),
    )
    assert orphan.common_dir_identity is not None
    repository = ForgeJobRepository(orphan.cache_dir / "forge-jobs.sqlite3")
    queued = repository.admit_workspace_purge(
        workspace_id=orphan.workspace_id,
        instance_token=orphan.instance_token,
        revision="orphan-identity",
    )
    claim = repository.claim(workspace_id=orphan.workspace_id, owner="worker-1")
    assert claim is not None
    digest = claim["payload"].get("inventory_digest")
    assert isinstance(digest, str)
    repository.bind_plan(claim, plan_digest=digest, items_total=0)
    repository.complete(claim, result_code="workspace_purged")
    return (
        orphan,
        {
            "workspace_id": orphan.workspace_id,
            "root": str(orphan.root),
            "common_dir": str(orphan.common_dir),
            "common_dir_device": orphan.common_dir_identity.device,
            "common_dir_inode": orphan.common_dir_identity.inode,
            "cache_dir": str(orphan.cache_dir),
            "instance_token": orphan.instance_token,
        },
        queued["job_id"],
    )


def enqueue_documentation_durably(calls: list[dict[str, object]]) -> Callable[..., object]:
    enqueue = checkpoint_admission.enqueue_doc_refresh

    def enqueue_and_record(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: LocalWorkspace | None = None,
    ) -> object:
        recorded: dict[str, object] = {
            "paths": paths,
            "deleted_source_paths": deleted_source_paths,
            "workspace": workspace,
        }
        if service is not None:
            recorded["service"] = service
        if force:
            recorded["force"] = force
        calls.append(recorded)
        return enqueue(
            service=service,
            force=force,
            paths=paths,
            deleted_source_paths=deleted_source_paths,
            workspace=workspace,
        )

    return enqueue_and_record


def assert_accepted_documentation_receipt(
    tools: _WorkspaceTools,
    receipt: SessionCheckpointReceipt,
) -> None:
    from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND

    documentation = receipt.documentation
    jobs = [job for job in receipt.jobs if job.kind == DOCS_REFRESH_KIND]
    workspace = tools.current_workspace()
    repository = open_job_repository(workspace)
    assert documentation.job_ids == [job.job_id for job in jobs]
    assert all(job.subscription_id for job in jobs)
    for job in jobs:
        durable = repository.status(workspace_id=workspace.workspace_id, job_id=job.job_id)
        assert durable is not None
        assert durable["kind"] == DOCS_REFRESH_KIND
        assert durable["state"] == job.state


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    root = tmp_path / "contextunity"
    root.mkdir()
    CanonicalGit.bind(root, monkeypatch)
    configure_workspace_environment(root, monkeypatch)
    try:
        yield root
    finally:
        reset_config()
