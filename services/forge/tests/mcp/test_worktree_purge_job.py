"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    create_purge_inventory,
    same_common_dir_git,
    workspace_config,
)

from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace import worktree_service
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.parametrize(
    ("attempts", "error_match", "expected_state", "result_code"),
    [
        pytest.param(
            1,
            "purge job is retryable",
            "queued",
            None,
            id="scheduled-retry",
        ),
        pytest.param(
            3,
            "purge job exhausted retryable attempts",
            "failed",
            "retry_exhausted",
            id="exhausted-operational-retry",
        ),
    ],
)
def test_worktree_purge_projects_retryable_repository_state(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    attempts: int,
    error_match: str,
    expected_state: str,
    result_code: str | None,
) -> None:
    from contextunity.forge.jobs.contracts import WORKSPACE_PURGE_KIND, ClaimedJob
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace,), workspace / ".git"),
    )
    job_ids: list[str] = []

    def register_failing_purge(
        registry: ForgeJobRegistry,
        _repository: ForgeJobRepository,
        **_kwargs: object,
    ) -> None:
        async def fail(claim: ClaimedJob) -> None:
            job_ids.append(claim["job_id"])
            raise ForgeJobHandlerError("injected_purge_failure", retryable=True)

        registry.register(WORKSPACE_PURGE_KIND, fail)

    monkeypatch.setattr(worktree_service, "register_workspace_purge_job", register_failing_purge)

    for attempt in range(attempts):
        match = error_match if attempt == attempts - 1 else "purge job is retryable"
        with pytest.raises(LocalEvidenceUnavailableError, match=match):
            tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert len(job_ids) == attempts
    assert len(set(job_ids)) == 1
    status = ForgeJobRepository(orphan.cache_dir / "forge-jobs.sqlite3").status(
        workspace_id=orphan.workspace_id,
        job_id=job_ids[0],
    )
    assert status["state"] == expected_state
    assert status["result_code"] == result_code
    assert orphan.cache_dir.exists()


def test_worktree_purge_rejects_nonretryable_repository_failure(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs.contracts import WORKSPACE_PURGE_KIND, ClaimedJob
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    create_purge_inventory(orphan)
    sibling.rmdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace,), workspace / ".git"),
    )

    def register_failing_purge(
        registry: ForgeJobRegistry,
        _repository: ForgeJobRepository,
        **_kwargs: object,
    ) -> None:
        async def fail(_claim: ClaimedJob) -> None:
            raise ForgeJobHandlerError("injected_purge_failure", retryable=False)

        registry.register(WORKSPACE_PURGE_KIND, fail)

    monkeypatch.setattr(worktree_service, "register_workspace_purge_job", register_failing_purge)

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="purge job did not complete"):
        tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert orphan.cache_dir.exists()


def test_worktree_purge_rejects_manifest_only_orphan_without_creating_a_jobs_database(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Purge accepts only an orphan that already has its own jobs database."""
    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    sibling = workspace.parent / "orphan"
    sibling.mkdir()
    monkeypatch.setattr(
        identity,
        "run_git",
        same_common_dir_git((workspace, sibling), workspace / ".git"),
    )
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    _ = tools.current_workspace()
    orphan = identity.resolve_workspace_root(sibling, cache_root=workspace.parent / ".cache")
    sibling.rmdir()
    monkeypatch.setattr(identity, "run_git", same_common_dir_git((workspace,), workspace / ".git"))

    with pytest.raises(LocalEvidenceInvalidArgumentError, match="untracked"):
        tools.worktree(action="purge", workspace_id=orphan.workspace_id)

    assert (orphan.cache_dir / "workspace-manifest.json").is_file()
    assert not (orphan.cache_dir / "forge-jobs.sqlite3").exists()
    assert not any(orphan.cache_dir.parent.glob(f".{orphan.workspace_id}.*.purging"))
