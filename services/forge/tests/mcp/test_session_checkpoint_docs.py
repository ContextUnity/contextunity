"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    assert_accepted_documentation_receipt,
    run_git,
    workspace_config,
)

from contextunity.forge.documentation.contracts import DocJobResult
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.workspace import checkpoint_admission
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_session_checkpoint_enqueues_changed_docs_once_and_reuses_receipt(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    first = tools.session_checkpoint()
    second = tools.session_checkpoint()

    expected = f"{workspace.name}/docs/architecture/local-evidence.md"
    assert first.documentation.status == "queued"
    assert first.documentation.paths == [expected]
    assert_accepted_documentation_receipt(tools, first)
    assert second.reused is True
    assert second.documentation.job_ids == first.documentation.job_ids


def test_session_checkpoint_enqueues_mixed_doc_refresh_and_delete(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    deleted_doc = workspace / "docs" / "architecture" / "deleted.md"
    deleted_doc.parent.mkdir(parents=True)
    deleted_doc.write_text("# Deleted\n", encoding="utf-8")
    run_git(workspace, "add", "docs/architecture/deleted.md")
    run_git(workspace, "commit", "-m", "document")
    deleted_doc.unlink()
    current_doc = workspace / "docs" / "architecture" / "current.md"
    current_doc.write_text("# Current\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert_accepted_documentation_receipt(tools, receipt)
    assert receipt.documentation.deleted_source_paths == ["docs/architecture/deleted.md"]
    assert receipt.documentation.paths == [f"{workspace.name}/docs/architecture/current.md"]


def test_session_checkpoint_batches_docs_at_queue_boundary(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "queued"
    assert len(receipt.documentation.job_ids) == 2
    assert_accepted_documentation_receipt(tools, receipt)
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    batch_sizes: list[int] = []
    for job_id in receipt.documentation.job_ids:
        claim = repository.claim(
            workspace_id=local_workspace.workspace_id,
            job_id=job_id,
            owner="checkpoint-batch-inspection",
        )
        assert claim is not None
        paths = claim["payload"]["paths"]
        deleted = claim["payload"]["deleted_source_paths"]
        assert isinstance(paths, list)
        assert all(isinstance(path, str) for path in paths)
        assert isinstance(deleted, list)
        assert deleted == []
        batch_sizes.append(len(paths))
    assert sorted(batch_sizes) == [1, 64]


def test_session_checkpoint_projects_multiple_jobs_and_subscriptions(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)

    first = tools.session_checkpoint()

    assert first.terminal_state == "pending"
    assert first.changed_path_count == 65
    assert len(first.changed_paths) == 64
    assert first.changed_paths_truncated is True
    assert len(first.documentation.subscription_ids) == 2
    first_subscription_ids = set(first.documentation.subscription_ids)
    for index, job_id in enumerate(first.documentation.job_ids):
        claim = repository.claim(
            workspace_id=local_workspace.workspace_id,
            job_id=job_id,
            owner=f"checkpoint-test-{index}",
        )
        assert claim is not None
        repository.complete(claim, result_code="documentation_updated")

    second = tools.session_checkpoint()

    assert second.reused is True
    assert second.terminal_state == "succeeded"
    assert {job.state for job in second.jobs} == {"succeeded"}
    assert second.documentation.job_ids == first.documentation.job_ids
    assert len(second.documentation.subscription_ids) == 2
    assert first_subscription_ids.isdisjoint(second.documentation.subscription_ids)


def test_session_checkpoint_retains_accepted_job_ids_after_later_batch_failure(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(65):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    calls = 0
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    def enqueue(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: LocalWorkspace | None = None,
    ) -> DocJobResult:
        nonlocal calls
        assert service is None
        assert force is False
        assert paths is not None
        assert deleted_source_paths is not None
        calls += 1
        if calls == 2:
            raise LocalEvidenceUnavailableError("queue unavailable")
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)
    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert len(receipt.documentation.job_ids) == 1
    assert calls == 2
    assert any("FORGE_LOCAL_EVIDENCE_UNAVAILABLE" in blocker for blocker in receipt.blockers)


def test_session_checkpoint_never_splits_rename_pair_at_batch_boundary(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    docs_root = workspace / "docs" / "batch"
    docs_root.mkdir(parents=True)
    for index in range(63):
        (docs_root / f"{index}.md").write_text(f"# {index}\n", encoding="utf-8")
    old_doc = workspace / "docs" / "old.md"
    old_doc.write_text("# Old\n", encoding="utf-8")
    run_git(workspace, "add", "docs")
    run_git(workspace, "commit", "-m", "documents")
    for index in range(63):
        (docs_root / f"{index}.md").write_text(f"# changed {index}\n", encoding="utf-8")
    old_doc.rename(workspace / "docs" / "new.md")
    run_git(workspace, "add", "-A")
    new_path = f"{workspace.name}/docs/new.md"
    enqueue_doc_refresh = checkpoint_admission.enqueue_doc_refresh

    def enqueue(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: LocalWorkspace | None = None,
    ) -> DocJobResult:
        assert service is None
        assert force is False
        if paths == [new_path] and deleted_source_paths == ["docs/old.md"]:
            raise LocalEvidenceUnavailableError("queue unavailable")
        return enqueue_doc_refresh(
            paths=paths, deleted_source_paths=deleted_source_paths, workspace=workspace
        )

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    monkeypatch.setattr(checkpoint_admission, "enqueue_doc_refresh", enqueue)
    receipt = tools.session_checkpoint()

    assert receipt.documentation.status == "blocked"
    assert len(receipt.documentation.job_ids) == 1
    assert receipt.documentation.deleted_source_paths == ["docs/old.md"]
    assert new_path in receipt.documentation.paths
    assert_accepted_documentation_receipt(tools, receipt)


@pytest.mark.parametrize(
    "expected_paths",
    [[f"docs/{index}.md" for index in range(257)], ["docs/" + "x" * 509]],
)
def test_session_checkpoint_bounds_expected_path_allowlist(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, expected_paths: list[str]
) -> None:
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="expected_paths"):
        tools.session_checkpoint(expected_paths=expected_paths)


def test_session_checkpoint_key_includes_selected_paths_and_refresh_options(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    first_doc = workspace / "docs" / "architecture" / "first.md"
    second_doc = workspace / "docs" / "architecture" / "second.md"
    first_doc.parent.mkdir(parents=True)
    first_doc.write_text("# First\n", encoding="utf-8")
    second_doc.write_text("# Second\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    first = tools.session_checkpoint(expected_paths=["docs/architecture/first.md"])
    second = tools.session_checkpoint(expected_paths=["docs/architecture/second.md"])

    assert first.reused is False
    assert second.reused is False
    assert first.documentation.paths == [f"{workspace.name}/docs/architecture/first.md"]
    assert second.documentation.paths == [f"{workspace.name}/docs/architecture/second.md"]
    assert_accepted_documentation_receipt(tools, first)
    assert_accepted_documentation_receipt(tools, second)


def test_session_checkpoint_receipt_changes_when_dirty_document_content_changes(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "mutable.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# First\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    first = tools.session_checkpoint(refresh_code_map="skip")
    doc.write_text("# Second\n", encoding="utf-8")
    second = tools.session_checkpoint(refresh_code_map="skip")

    assert first.changed_set_fingerprint != second.changed_set_fingerprint
    assert second.reused is False
    assert second.documentation.subscription_ids != first.documentation.subscription_ids
    assert_accepted_documentation_receipt(tools, first)
    assert_accepted_documentation_receipt(tools, second)


def test_session_checkpoint_skips_secret_like_git_path_without_blocking_allowed_work(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    (workspace / ".env.local").write_text("TOKEN=secret", encoding="utf-8")
    doc = workspace / "docs" / "allowed.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Allowed\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    receipt = tools.session_checkpoint(expected_paths=["docs/allowed.md"], refresh_code_map="skip")

    assert receipt.documentation.status == "queued"
    assert ".env.local" in receipt.unowned_paths
    assert_accepted_documentation_receipt(tools, receipt)


def test_session_checkpoint_key_includes_refresh_policy(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import service as tools

    doc = workspace / "docs" / "architecture" / "local-evidence.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# Local evidence\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    skipped = tools.session_checkpoint(refresh_docs="skip")
    queued = tools.session_checkpoint(refresh_docs="auto")

    assert skipped.documentation.status == "skipped"
    assert queued.reused is False
    assert queued.documentation.status == "queued"
    assert len(queued.documentation.job_ids) == 1
    assert_accepted_documentation_receipt(tools, queued)
