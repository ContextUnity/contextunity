"""Documentation job producer and status-contract tests."""

from pathlib import Path

import pytest
from support.documentation_jobs import documentation_workspace as _workspace

from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.workspace.identity import LocalWorkspace


def _repository_for(
    workspace: LocalWorkspace, repository: ForgeJobRepository
) -> ForgeJobRepository:
    """Resolve the exact disposable repository for one workspace."""
    assert workspace.workspace_id == "workspace-1"
    return repository


def test_documentation_producer_uses_explicit_workspace_without_global_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def open_repository(selected: LocalWorkspace) -> ForgeJobRepository:
        return _repository_for(selected, repository)

    def unexpected_workspace_resolution() -> LocalWorkspace:
        pytest.fail("explicit workspace must not be re-resolved")

    monkeypatch.setattr(
        documentation_jobs,
        "resolve_job_workspace",
        unexpected_workspace_resolution,
    )
    monkeypatch.setattr(
        documentation_jobs,
        "open_job_repository",
        open_repository,
    )

    result = documentation_jobs.enqueue_doc_refresh_job(
        paths=["docs/architecture.md"],
        workspace=workspace,
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "queued"


def test_documentation_producer_canonicalizes_deletion_only_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def open_repository(selected: LocalWorkspace) -> ForgeJobRepository:
        return _repository_for(selected, repository)

    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", open_repository)

    result = documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["docs/old.md"])

    assert result["status"] == "queued"
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    assert claim["payload"] == {
        "service": None,
        "force": False,
        "paths": None,
        "deleted_source_paths": ["docs/old.md"],
    }


def test_documentation_producer_accepts_deleted_service_markdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def open_repository(selected: LocalWorkspace) -> ForgeJobRepository:
        return _repository_for(selected, repository)

    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", open_repository)

    documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["services/brain/README.md"])
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None

    assert claim["payload"] == {
        "service": None,
        "force": False,
        "paths": None,
        "deleted_source_paths": ["services/brain/README.md"],
    }


@pytest.mark.parametrize(
    ("operation", "source_path", "error"),
    [
        ("delete", ".agents/README.md", "Invalid documentation source"),
        ("delete", "services/brain/secrets/README.md", "Invalid documentation source"),
        ("refresh", ".agents/README.md", "Invalid workspace-relative"),
        ("refresh", "services/brain/secrets/README.md", "Invalid workspace-relative"),
        ("rename", "services/brain/secrets/README.md", "Invalid workspace-relative"),
    ],
)
def test_documentation_producer_rejects_non_admissible_source(
    operation: str,
    source_path: str,
    error: str,
) -> None:
    with pytest.raises(ForgeLabInvalidArgumentError, match=error):
        if operation == "delete":
            documentation_jobs.enqueue_doc_delete_job([source_path])
        elif operation == "refresh":
            documentation_jobs.enqueue_doc_refresh_job(paths=[source_path])
        else:
            documentation_jobs.enqueue_doc_rename_job(
                from_source_path="docs/old.md",
                replacement_path=source_path,
            )
