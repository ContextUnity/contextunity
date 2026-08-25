"""Local MCP guarded-operation regressions."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Never

import pytest

_STATE_ENV = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
_LEASE_ENV = "CU_FORGE_LOCAL_MCP_LEASE_ID"
_WRITE_ENABLED_ENV = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"


def _current_process_identity() -> str:
    pid = os.getpid()
    process_stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    return f"{pid}:{process_stat.rpartition(')')[2].split()[19]}"


def _operational_profile() -> dict[str, int | bool]:
    return {
        "global_limit": 12,
        "heavy_limit": 2,
        "long_poll_limit": 4,
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
        "code_map_cache_reuse_enabled": False,
    }


def _configure_local_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    pid = os.getpid()
    process_identity = _current_process_identity()
    state_path = tmp_path / "mcp-brain.json"
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "sha256:active",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "brain-7001",
                "leases": {
                    "active": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "cursor-agent",
                        "write_contract": "sha256:active",
                        "acquired_order": 1,
                    },
                    "client": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "pi",
                        "write_contract": "sha256:client",
                        "worker_contract": "sha256:worker",
                        "acquired_order": 2,
                    },
                },
                "lease_sequence": 2,
            }
        ),
        encoding="utf-8",
    )
    state_path.chmod(0o600)
    monkeypatch.setenv(_STATE_ENV, str(state_path))
    monkeypatch.setenv(_LEASE_ENV, "client")
    monkeypatch.setenv(_WRITE_ENABLED_ENV, "1")


def _unexpected_enqueue(**_kwargs: object) -> Never:
    pytest.fail("local MCP contract rejection must precede queue I/O")


def test_unavailable_contract_never_authorizes_a_matching_placeholder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(monkeypatch, tmp_path)
    state_path = Path(os.environ[_STATE_ENV])
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["fingerprint"] = "unavailable"
    payload["leases"]["client"]["write_contract"] = "unavailable"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_dead_local_borrower_never_authorizes_a_matching_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(monkeypatch, tmp_path)
    state_path = Path(os.environ[_STATE_ENV])
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["fingerprint"] = "sha256:matching"
    payload["leases"]["active"]["write_contract"] = "sha256:matching"
    payload["leases"]["client"]["write_contract"] = "sha256:matching"
    payload["leases"]["client"]["process_identity"] = "dead-or-reused"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_code_map_build_rejects_mismatched_local_mcp_before_workspace_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import code_map_service

    _configure_local_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        code_map_service,
        "_workspace",
        lambda: pytest.fail("mismatched client must not resolve a workspace"),
    )

    with pytest.raises(McpWriteContractMismatchError):
        code_map_service.code_map_build()


def test_session_checkpoint_rejects_mismatched_local_mcp_before_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import checkpoint_service, service

    _configure_local_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        checkpoint_service,
        "_workspace",
        lambda: pytest.fail("mismatched client must not resolve a workspace"),
    )

    with pytest.raises(McpWriteContractMismatchError):
        service.session_checkpoint()


def test_checkpoint_service_rejects_mismatched_local_mcp_before_workspace_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError
    from contextunity.forge.workspace import checkpoint_service

    _configure_local_client(monkeypatch, tmp_path)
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

    _configure_local_client(monkeypatch, tmp_path)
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


def test_mismatched_write_error_survives_mcp_adaptation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp.exceptions import ToolError

    from contextunity.forge.mcp import server

    _configure_local_client(monkeypatch, tmp_path)
    monkeypatch.setattr(
        server,
        "_get_forge_config",
        lambda: SimpleNamespace(workspace_tools_enabled=True),
    )
    local_server = server.create_local_mcp()

    with pytest.raises(ToolError) as captured:
        asyncio.run(local_server.call_tool("enqueue_doc_delete", {"source_paths": ["docs/old.md"]}))

    assert json.loads(str(captured.value)) == {
        "active_hash": "sha256:active",
        "active_name": "cursor-agent",
        "active_pid": os.getpid(),
        "client_hash": "sha256:client",
        "error_code": "MCP_WRITE_CONTRACT_MISMATCH",
        "message": f"Write blocked: active lease is owned by pid {os.getpid()} (cursor-agent)",
        "retryable": True,
    }


def test_matching_local_mcp_may_enqueue_and_read_tools_ignore_the_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    _configure_local_client(monkeypatch, tmp_path)
    state_path = Path(os.environ[_STATE_ENV])
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["fingerprint"] = "sha256:matching"
    payload["leases"]["active"]["write_contract"] = "sha256:matching"
    payload["leases"]["client"]["write_contract"] = "sha256:matching"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    expected = {"job_id": "job-1", "status": "queued"}

    def enqueue(**_kwargs: object) -> dict[str, str]:
        return expected

    def read_status(_job_id: str) -> dict[str, str | int | None]:
        return {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "queued",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": None,
        }

    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", enqueue)
    monkeypatch.setattr(
        doc_job_tools,
        "read_doc_job_status",
        read_status,
    )

    assert doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"]) == expected
    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")
    assert status.status == "queued"
