"""Local MCP guarded-operation regressions."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from pathlib import Path
from typing import Never

import pytest
from support.mcp_write_contract import (
    configure_local_mcp_client,
    manifest_lease,
    read_manifest_payload,
    write_manifest_payload,
)


def _unexpected_enqueue(*_args: object, **_kwargs: object) -> Never:
    pytest.fail("local MCP contract rejection must precede queue I/O")


def _durable_queue_state(database: Path) -> tuple[int, tuple[tuple[str, str], ...]]:
    """Return the isolated queue's persisted count and ordered job states."""
    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT job_id, state FROM forge_jobs ORDER BY sequence"
        ).fetchall()
    return len(rows), tuple((str(row[0]), str(row[1])) for row in rows)


def test_unavailable_contract_never_authorizes_a_matching_placeholder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    state_path = configure_local_mcp_client(monkeypatch, tmp_path)
    payload = read_manifest_payload(state_path)
    payload["fingerprint"] = "unavailable"
    manifest_lease(payload, "client")["write_contract"] = "unavailable"
    write_manifest_payload(state_path, payload)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_dead_local_borrower_never_authorizes_a_matching_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    state_path = configure_local_mcp_client(monkeypatch, tmp_path)
    payload = read_manifest_payload(state_path)
    payload["fingerprint"] = "sha256:matching"
    manifest_lease(payload, "active")["write_contract"] = "sha256:matching"
    client_lease = manifest_lease(payload, "client")
    client_lease["write_contract"] = "sha256:matching"
    client_lease["process_identity"] = "dead-or-reused"
    write_manifest_payload(state_path, payload)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_code_map_build_rejects_mismatched_local_mcp_before_workspace_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import code_map_service

    configure_local_mcp_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        code_map_service,
        "_workspace",
        lambda: pytest.fail("mismatched client must not resolve a workspace"),
    )

    with pytest.raises(McpWriteContractMismatchError):
        code_map_service.code_map_build()


def test_checkpoint_service_rejects_mismatched_local_mcp_before_workspace_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import checkpoint_service

    configure_local_mcp_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        checkpoint_service,
        "_workspace",
        lambda: pytest.fail("mismatched client must not resolve a workspace"),
    )

    with pytest.raises(McpWriteContractMismatchError):
        checkpoint_service.session_checkpoint()


@pytest.mark.parametrize("operation", ["subscribe", "acknowledge"])
def test_workspace_job_mutations_reject_mismatched_local_mcp_before_workspace_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import jobs_api

    configure_local_mcp_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        jobs_api,
        "_workspace",
        lambda: pytest.fail("mismatched client must not resolve a workspace"),
    )

    with pytest.raises(McpWriteContractMismatchError):
        if operation == "subscribe":
            jobs_api.subscribe_workspace_job("00000000-0000-0000-0000-000000000001", "consumer")
        else:
            jobs_api.acknowledge_workspace_job_events("00000000-0000-0000-0000-000000000001", 0)


def test_registered_local_mcp_adapts_mismatch_error_without_enqueuing_documentation_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp.exceptions import ToolError

    from contextunity.forge.documentation import jobs as documentation_jobs
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.mcp import server
    from contextunity.forge.workspace.worktree_contracts import LocalWorkspace

    configure_local_mcp_client(monkeypatch, tmp_path)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path,
        workspace_id="guarded-operations",
    )
    database = tmp_path / "guarded-operations.sqlite3"
    repository = ForgeJobRepository(database)

    def isolated_workspace() -> LocalWorkspace:
        return workspace

    def isolated_repository(_workspace: LocalWorkspace | None = None) -> ForgeJobRepository:
        return repository

    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", isolated_workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", isolated_repository)
    before = _durable_queue_state(database)
    assert before == (0, ())
    local_server = server.create_local_mcp()

    with pytest.raises(ToolError) as captured:
        asyncio.run(local_server.call_tool("enqueue_doc_delete", {"source_paths": ["docs/old.md"]}))

    assert _durable_queue_state(database) == before
    assert json.loads(str(captured.value)) == {
        "active_hash": "sha256:active",
        "active_name": "cursor-agent",
        "active_pid": os.getpid(),
        "client_hash": "sha256:client",
        "error_code": "MCP_WRITE_CONTRACT_MISMATCH",
        "message": f"Write blocked: active lease is owned by pid {os.getpid()} (cursor-agent)",
        "retryable": True,
    }
