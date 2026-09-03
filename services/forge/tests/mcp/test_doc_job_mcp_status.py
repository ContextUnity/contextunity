"""Public MCP status regressions backed by persisted Forge job state."""

import json
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict
from support.documentation_jobs import documentation_refresh_payload, documentation_workspace
from support.mcp_write_contract import configure_local_mcp_client

from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.identity import LocalWorkspace


def _repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[LocalWorkspace, ForgeJobRepository]:
    """Bind the public status reader to one real isolated Forge job store."""
    workspace = documentation_workspace(tmp_path)
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    return workspace, ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")


def _configure_matching_local_mcp_write_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Configure the real local-MCP guard with matching active and client leases."""
    configure_local_mcp_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )


def _enqueue_documentation_job(
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
    *,
    resource_key: str = "docs:status",
    payload: JsonDict | None = None,
) -> str:
    """Persist one canonical documentation refresh job for status readback."""
    job_payload = payload
    if job_payload is None:
        job_payload = documentation_refresh_payload(
            service=None,
            force=False,
            paths=None,
            deleted_source_paths=[],
        )
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_REFRESH_KIND,
        resource_key=resource_key,
        revision="status-revision",
        payload=job_payload,
    )
    return result["job_id"]


async def _public_doc_job_call(tool_name: str, arguments: JsonDict) -> JsonDict:
    """Call one registered documentation-job tool through its public FastMCP boundary."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import doc_job_tools

    mcp = FastMCP("doc-job-status")
    doc_job_tools.register(mcp)
    async with Client(mcp) as client:
        called = await client.call_tool(tool_name, arguments)
    assert called.structured_content is not None
    return as_json_dict(called.structured_content)


async def _public_status(job_id: str) -> JsonDict:
    """Read one documentation job through its registered public FastMCP tool."""
    return await _public_doc_job_call("get_doc_job_status", {"job_id": job_id})


@pytest.mark.asyncio
async def test_doc_job_mcp_enqueue_coalesces_and_reads_queued_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_matching_local_mcp_write_contract(tmp_path, monkeypatch)
    _repository(tmp_path, monkeypatch)

    arguments: JsonDict = {"paths": [f"docs/{index:02d}-{'x' * 480}.md" for index in range(64)]}

    first = await _public_doc_job_call("enqueue_doc_refresh", arguments)
    second = await _public_doc_job_call("enqueue_doc_refresh", arguments)
    status = await _public_status(str(first["job_id"]))

    assert first == second
    assert status["job_id"] == first["job_id"]
    assert status["status"] == "queued"
    assert status["files_total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{}, {"paths": []}], ids=["omitted", "empty"])
async def test_doc_job_mcp_enqueue_accepts_no_argument_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: JsonDict,
) -> None:
    _configure_matching_local_mcp_write_contract(tmp_path, monkeypatch)
    _repository(tmp_path, monkeypatch)

    result = await _public_doc_job_call("enqueue_doc_refresh", arguments)

    assert result["status"] == "queued"


@pytest.mark.asyncio
async def test_doc_job_mcp_status_sanitizes_persisted_failed_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, repository = _repository(tmp_path, monkeypatch)
    resource_sentinel = "resource-secret-sentinel"
    payload_sentinel = "payload-secret-sentinel"
    unknown_error_sentinel = "unrecognized-failure-sentinel"
    safe_job_id = _enqueue_documentation_job(
        repository,
        workspace,
        resource_key=f"docs:{resource_sentinel}",
        payload={"private_payload": payload_sentinel},
    )
    unknown_job_id = _enqueue_documentation_job(
        repository,
        workspace,
        resource_key="docs:unknown-failure",
    )
    safe_claim = repository.claim(workspace_id=workspace.workspace_id, owner="status-worker")
    unknown_claim = repository.claim(workspace_id=workspace.workspace_id, owner="status-worker")
    assert safe_claim is not None
    assert unknown_claim is not None
    repository.update_progress(safe_claim, items_total=3, items_completed=2, items_failed=1)
    repository.fail(safe_claim, error_code="source_revision_changed", retryable=False)
    repository.fail(unknown_claim, error_code=unknown_error_sentinel, retryable=False)

    safe_persisted = repository.status(workspace_id=workspace.workspace_id, job_id=safe_job_id)
    unknown_persisted = repository.status(
        workspace_id=workspace.workspace_id, job_id=unknown_job_id
    )
    safe_response = await _public_status(safe_job_id)
    unknown_response = await _public_status(unknown_job_id)

    assert safe_persisted["state"] == "failed"
    assert safe_persisted["error_code"] == "source_revision_changed"
    assert safe_response == {
        "job_id": safe_job_id,
        "status": "failed",
        "files_total": 3,
        "files_completed": 2,
        "files_failed": 1,
        "error_code": "FORGE_DOC_JOB_FAILED",
        "error": "Documentation job failed; inspect local worker logs",
        "failure_reason": "source_revision_changed",
        "successor_job_id": None,
        "successor_state": None,
    }
    assert unknown_persisted["state"] == "failed"
    assert unknown_persisted["error_code"] == unknown_error_sentinel
    assert unknown_response["failure_reason"] == "unknown_failure"
    assert unknown_response["error_code"] == "FORGE_DOC_JOB_FAILED"
    assert unknown_error_sentinel not in json.dumps(unknown_response)
    public_status = json.dumps([safe_response, unknown_response])
    assert resource_sentinel not in public_status
    assert payload_sentinel not in public_status


@pytest.mark.asyncio
async def test_doc_job_mcp_status_projects_persisted_successor_mapping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, repository = _repository(tmp_path, monkeypatch)
    job_id = _enqueue_documentation_job(repository, workspace)
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="status-worker")
    assert claim is not None
    successor = repository.replace_with_successor(
        claim,
        revision="successor-revision",
        payload=documentation_refresh_payload(
            service=None,
            force=False,
            paths=None,
            deleted_source_paths=[],
        ),
    )

    persisted = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    response = await _public_status(job_id)

    assert persisted["state"] == "superseded"
    assert persisted["error_code"] is None
    assert persisted["successor_job_id"] == successor["job_id"]
    assert persisted["successor_state"] == successor["state"]
    assert response["status"] == persisted["state"]
    assert response["successor_job_id"] == persisted["successor_job_id"]
    assert response["successor_state"] == persisted["successor_state"]
    assert response["error_code"] is None
    assert response["error"] is None


@pytest.mark.asyncio
async def test_doc_job_mcp_status_does_not_report_persisted_recovery_as_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, repository = _repository(tmp_path, monkeypatch)
    job_id = _enqueue_documentation_job(repository, workspace)
    queued = await _public_status(job_id)
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="status-worker")
    assert claim is not None
    running = await _public_status(job_id)
    repository.update_progress(claim, items_total=3, items_completed=2, items_failed=1)
    in_progress = await _public_status(job_id)
    assert repository.recover_interrupted(workspace_id=workspace.workspace_id) == 1

    persisted = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    response = await _public_status(job_id)

    assert queued == {
        "job_id": job_id,
        "status": "queued",
        "files_total": 0,
        "files_completed": 0,
        "files_failed": 0,
        "error_code": None,
        "error": None,
        "failure_reason": None,
        "successor_job_id": None,
        "successor_state": None,
    }
    assert running["status"] == "running"
    assert (
        running["files_total"],
        running["files_completed"],
        running["files_failed"],
    ) == (0, 0, 0)
    files_total = in_progress["files_total"]
    files_completed = in_progress["files_completed"]
    files_failed = in_progress["files_failed"]
    assert (files_total, files_completed, files_failed) == (3, 2, 1)
    assert isinstance(files_total, int)
    assert isinstance(files_completed, int)
    assert isinstance(files_failed, int)
    assert files_completed + files_failed <= files_total
    assert persisted["state"] == "queued"
    assert persisted["error_code"] == "worker_recovered"
    assert response["status"] == persisted["state"]
    assert (
        response["files_total"],
        response["files_completed"],
        response["files_failed"],
    ) == (3, 2, 1)
    assert response["error_code"] is None
    assert response["error"] is None
    assert response["failure_reason"] is None
    assert response["successor_job_id"] is None
    assert response["successor_state"] is None
