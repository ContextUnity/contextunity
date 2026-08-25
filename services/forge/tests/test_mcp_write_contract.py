"""Local MCP write-contract admission regressions."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Never

import pytest
from contextunity.core.types import JsonDict, is_json_dict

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


def _write_state(
    path: Path,
    *,
    active_contract: str,
    client_contract: str,
    worker_contract: str = "sha256:worker",
) -> None:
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
                        "worker_contract": worker_contract,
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


def _read_json_object(path: Path) -> JsonDict:
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    assert is_json_dict(payload)
    return payload


def _unexpected_enqueue(**_kwargs: object) -> Never:
    pytest.fail("local MCP contract rejection must precede queue I/O")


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
    def enqueue(**_kwargs: object) -> dict[str, str]:
        return expected

    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", enqueue)

    assert doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"]) == expected


def test_doc_enqueue_rejects_mismatched_local_mcp_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractMismatchError

    _configure_local_client(monkeypatch, tmp_path)
    monkeypatch.setenv(_WRITE_ENABLED_ENV, "0")
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractMismatchError) as captured:
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])

    assert captured.value.active_pid == os.getpid()
    assert captured.value.active_name == "cursor-agent"
    assert captured.value.active_hash == "sha256:active"
    assert captured.value.client_hash == "sha256:client"


@pytest.mark.parametrize(
    "mutation",
    ("missing", "tampered"),
)
def test_doc_enqueue_rejects_missing_or_tampered_operational_profile_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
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
    payload = _read_json_object(state_path)
    if mutation == "missing":
        payload.pop("operational_profile")
    else:
        profile = payload.get("operational_profile")
        assert is_json_dict(profile)
        profile["global_limit"] = 13
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    state_path.chmod(0o600)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


@pytest.mark.parametrize(
    ("section", "record", "field"),
    (
        ("capacity", None, "global_limit"),
        ("capacity", None, "heavy_limit"),
        ("capacity", None, "long_poll_limit"),
        ("operational_profile", None, "global_limit"),
        ("operational_profile", None, "heavy_limit"),
        ("operational_profile", None, "long_poll_limit"),
        ("operational_profile", None, "code_map_refresh_quiet_delay_ms"),
        ("operational_profile", None, "code_map_refresh_max_delay_ms"),
        ("operational_profile", None, "jobs_idle_poll_ms"),
        ("leases", "active", "pid"),
        ("leases", "client", "pid"),
        ("leases", "active", "acquired_order"),
        ("leases", "client", "acquired_order"),
    ),
)
def test_doc_enqueue_rejects_boolean_write_contract_integer_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    section: str,
    record: str | None,
    field: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    _configure_local_client(monkeypatch, tmp_path)
    state_path = tmp_path / "mcp-brain.json"
    payload = _read_json_object(state_path)
    target = payload.get(section)
    assert is_json_dict(target)
    if record is not None:
        target = target.get(record)
        assert is_json_dict(target)
    target[field] = True
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    state_path.chmod(0o600)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_private_state_rejects_unsafe_and_malformed_manifests(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    state_path = tmp_path / "mcp-brain.json"
    _write_state(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    state_path.chmod(0o644)
    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=state_path, lease_id="client")
        )

    state_path.chmod(0o600)
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    payload["schema"] = "invalid"
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=state_path, lease_id="client")
        )

    state_path.write_text("{malformed", encoding="utf-8")
    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=state_path, lease_id="client")
        )

    target_path = tmp_path / "target.json"
    _write_state(
        target_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    symlink_path = tmp_path / "manifest-link.json"
    symlink_path.symlink_to(target_path)
    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(runtime_state_path=symlink_path, lease_id="client")
        )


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
    operational_profile: mcp_brain_contract.OperationalProfile = {
        "global_limit": 12,
        "heavy_limit": 2,
        "long_poll_limit": 4,
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
        "code_map_cache_reuse_enabled": False,
    }
    state: mcp_brain_contract.RuntimeState = {
        "schema": mcp_brain_contract.STATE_SCHEMA,
        "endpoint": "127.0.0.1:50151",
        "fingerprint": contract,
        "capacity": {
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
        },
        "operational_profile": operational_profile,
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
