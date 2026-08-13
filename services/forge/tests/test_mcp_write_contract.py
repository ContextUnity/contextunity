"""Local MCP write-contract admission regressions."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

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


def _write_state(path: Path, *, active_contract: str, client_contract: str) -> None:
    pid = os.getpid()
    process_identity = _current_process_identity()
    path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": active_contract,
                "capacity": {
                    "global_limit": 12,
                    "heavy_limit": 2,
                    "long_poll_limit": 4,
                },
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "brain-7001",
                "leases": {
                    "active": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "cursor-agent",
                        "write_contract": active_contract,
                        "acquired_order": 1,
                    },
                    "client": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "pi",
                        "write_contract": client_contract,
                        "acquired_order": 2,
                    },
                },
                "lease_sequence": 2,
            }
        ),
        encoding="utf-8",
    )
    path.chmod(0o600)


def _configure_local_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    active_contract: str = "sha256:active",
    client_contract: str = "sha256:client",
) -> None:
    state_path = tmp_path / "mcp-brain.json"
    _write_state(
        state_path,
        active_contract=active_contract,
        client_contract=client_contract,
    )
    monkeypatch.setenv(_STATE_ENV, str(state_path))
    monkeypatch.setenv(_LEASE_ENV, "client")
    monkeypatch.setenv(_WRITE_ENABLED_ENV, "1")


def test_promoted_local_lease_may_write_without_mcp_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    monkeypatch.setenv(_WRITE_ENABLED_ENV, "0")
    expected = {"job_id": "job-promoted", "status": "queued"}
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", lambda **_kwargs: expected)

    assert doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"]) == expected


def test_doc_enqueue_rejects_mismatched_local_mcp_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError

    _configure_local_client(monkeypatch, tmp_path)
    monkeypatch.setenv(_WRITE_ENABLED_ENV, "0")
    monkeypatch.setattr(
        doc_job_tools,
        "enqueue_doc_refresh_job",
        lambda **_kwargs: pytest.fail("mismatched client must not enqueue"),
    )

    with pytest.raises(McpWriteContractMismatchError) as captured:
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])

    assert captured.value.active_pid == os.getpid()
    assert captured.value.active_name == "cursor-agent"
    assert captured.value.active_hash == "sha256:active"
    assert captured.value.client_hash == "sha256:client"


@pytest.mark.parametrize(
    "mutate",
    (
        lambda payload: payload.pop("operational_profile"),
        lambda payload: payload["operational_profile"].update({"global_limit": 13}),
    ),
)
def test_doc_enqueue_rejects_missing_or_tampered_operational_profile_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutate: object,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    state_path = tmp_path / "mcp-brain.json"
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    assert callable(mutate)
    mutate(payload)
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    state_path.chmod(0o600)
    monkeypatch.setattr(
        doc_job_tools,
        "enqueue_doc_refresh_job",
        lambda **_kwargs: pytest.fail("invalid operational profile must reject before queue I/O"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


@pytest.mark.parametrize(
    "mutate",
    (
        lambda payload: payload["capacity"].update({"global_limit": True}),
        lambda payload: payload["capacity"].update({"heavy_limit": True}),
        lambda payload: payload["capacity"].update({"long_poll_limit": True}),
        lambda payload: payload["operational_profile"].update({"global_limit": True}),
        lambda payload: payload["operational_profile"].update({"heavy_limit": True}),
        lambda payload: payload["operational_profile"].update({"long_poll_limit": True}),
        lambda payload: payload["operational_profile"].update(
            {"code_map_refresh_quiet_delay_ms": True}
        ),
        lambda payload: payload["operational_profile"].update(
            {"code_map_refresh_max_delay_ms": True}
        ),
        lambda payload: payload["operational_profile"].update({"jobs_idle_poll_ms": True}),
        lambda payload: payload["leases"]["active"].update({"pid": True}),
        lambda payload: payload["leases"]["client"].update({"pid": True}),
        lambda payload: payload["leases"]["active"].update({"acquired_order": True}),
        lambda payload: payload["leases"]["client"].update({"acquired_order": True}),
    ),
)
def test_doc_enqueue_rejects_boolean_write_contract_integer_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutate: object,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(monkeypatch, tmp_path)
    state_path = tmp_path / "mcp-brain.json"
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    assert callable(mutate)
    mutate(payload)
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    state_path.chmod(0o600)
    monkeypatch.setattr(
        doc_job_tools,
        "enqueue_doc_refresh_job",
        lambda **_kwargs: pytest.fail("boolean contract integer must reject before queue I/O"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_private_state_rejects_unsafe_and_malformed_manifests(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        _private_state,
    )

    state_path = tmp_path / "mcp-brain.json"
    _write_state(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    state_path.chmod(0o644)
    with pytest.raises(McpWriteContractUnavailableError):
        _private_state(state_path)

    state_path.chmod(0o600)
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["schema"] = "invalid"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(McpWriteContractUnavailableError):
        _private_state(state_path)

    state_path.write_text("{malformed", encoding="utf-8")
    with pytest.raises(McpWriteContractUnavailableError):
        _private_state(state_path)

    target_path = tmp_path / "target.json"
    _write_state(
        target_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    symlink_path = tmp_path / "manifest-link.json"
    symlink_path.symlink_to(target_path)
    with pytest.raises(McpWriteContractUnavailableError):
        _private_state(symlink_path)


def test_mcp_error_adapts_implicitly_chained_contract_errors() -> None:
    from contextunity.forge.mcp.errors import _contextunity_error
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError

    mismatch = McpWriteContractMismatchError(
        active_pid=7101,
        active_name="cursor-agent",
        active_hash="sha256:active",
        client_hash="sha256:client",
    )
    try:
        try:
            raise mismatch
        except McpWriteContractMismatchError:
            raise RuntimeError("wrapper")
    except RuntimeError as wrapper:
        assert _contextunity_error(wrapper) is mismatch


def test_explicit_local_write_context_enforces_the_same_lease_contract(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractMismatchError,
        require_local_mcp_write_contract,
    )

    state_path = tmp_path / "mcp-brain.json"
    _write_state(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )

    with pytest.raises(McpWriteContractMismatchError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=state_path, lease_id="client")
        )


def test_forge_accepts_the_live_cli_runtime_state_schema(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        require_local_mcp_write_contract,
    )

    contract = "sha256:current"
    lease_id = "live-client"
    state_path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state: mcp_brain_contract.RuntimeState = {
        "schema": mcp_brain_contract.STATE_SCHEMA,
        "endpoint": "127.0.0.1:50151",
        "fingerprint": contract,
        "capacity": {
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
        },
        "operational_profile": _operational_profile(),
        "pid": os.getpid(),
        "process_identity": _current_process_identity(),
        "leases": {
            lease_id: {
                "pid": os.getpid(),
                "process_identity": _current_process_identity(),
                "client_name": "schema-contract-test",
                "write_contract": contract,
                "acquired_order": 1,
            }
        },
        "lease_sequence": 1,
    }
    mcp_brain_state.write_state(
        state_path,
        state,
    )

    assert (
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=state_path, lease_id=lease_id)
        )
        == contract
    )


def test_inherited_worker_contract_requires_and_returns_active_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        require_inherited_local_mcp_write_contract,
    )

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    assert require_inherited_local_mcp_write_contract() == "sha256:matching"

    monkeypatch.delenv(_LEASE_ENV)
    with pytest.raises(McpWriteContractUnavailableError):
        require_inherited_local_mcp_write_contract()


def test_unavailable_contract_never_authorizes_a_matching_placeholder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="unavailable",
        client_contract="unavailable",
    )
    monkeypatch.setattr(
        doc_job_tools,
        "enqueue_doc_refresh_job",
        lambda **_kwargs: pytest.fail("unavailable contract must not enqueue"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_dead_local_borrower_never_authorizes_a_matching_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    state_path = Path(os.environ[_STATE_ENV])
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["leases"]["client"]["process_identity"] = "dead-or-reused"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(
        doc_job_tools,
        "enqueue_doc_refresh_job",
        lambda **_kwargs: pytest.fail("dead borrower must not enqueue"),
    )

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

    _configure_local_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    expected = {"job_id": "job-1", "status": "queued"}
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", lambda **_kwargs: expected)
    monkeypatch.setattr(
        doc_job_tools,
        "read_doc_job_status",
        lambda _job_id: {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "queued",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": None,
        },
    )

    assert doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"]) == expected
    status = doc_job_tools.get_doc_job_status("00000000-0000-0000-0000-000000000001")
    assert status.status == "queued"
