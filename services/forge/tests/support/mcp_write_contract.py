"""Typed schema-2 local MCP write-contract manifest fixtures."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from contextunity.cli.local import mcp_brain_contract, mcp_brain_state
from contextunity.core.types import JsonDict, is_json_dict

LOCAL_MCP_RUNTIME_STATE_ENV = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
LOCAL_MCP_RUNTIME_DIR_ENV = "CU_FORGE_LOCAL_MCP_RUNTIME_DIR"
LOCAL_MCP_LEASE_ID_ENV = "CU_FORGE_LOCAL_MCP_LEASE_ID"
LOCAL_MCP_WRITE_ENABLED_ENV = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"
LOCAL_MCP_WORKER_CONTRACT_ENV = "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"
LOCAL_MCP_EXPECTED_ENDPOINT_ENV = "CU_FORGE_LOCAL_MCP_EXPECTED_ENDPOINT"
DEFAULT_LOCAL_MCP_ENDPOINT = "127.0.0.1:50151"


def local_mcp_state_path(runtime_dir: Path, endpoint: str = DEFAULT_LOCAL_MCP_ENDPOINT) -> Path:
    """Return the canonical private manifest name for one expected endpoint."""
    suffix = hashlib.sha256(endpoint.encode()).hexdigest()[:16]
    return runtime_dir / f"mcp-brain-{suffix}.json"


def current_process_identity() -> str:
    """Return the current test process identity required by a live lease."""
    identity = mcp_brain_state.process_identity(os.getpid())
    assert identity is not None
    return identity


def _operational_profile() -> mcp_brain_contract.OperationalProfile:
    return {
        "global_limit": 12,
        "heavy_limit": 2,
        "long_poll_limit": 4,
        "code_map_refresh_quiet_delay_ms": 300,
        "code_map_refresh_max_delay_ms": 2000,
        "jobs_idle_poll_ms": 100,
        "code_map_cache_reuse_enabled": False,
    }


def schema_2_manifest(
    *,
    active_contract: str = "sha256:active",
    client_contract: str = "sha256:client",
    worker_contract: str = "sha256:worker",
    fingerprint: str | None = None,
    endpoint: str = DEFAULT_LOCAL_MCP_ENDPOINT,
) -> mcp_brain_contract.RuntimeState:
    """Build a valid two-lease schema-2 manifest for local guard tests."""
    pid = os.getpid()
    process_identity = current_process_identity()
    profile = _operational_profile()
    return {
        "schema": mcp_brain_contract.STATE_SCHEMA,
        "endpoint": endpoint,
        "fingerprint": active_contract if fingerprint is None else fingerprint,
        "capacity": {
            "global_limit": profile["global_limit"],
            "heavy_limit": profile["heavy_limit"],
            "long_poll_limit": profile["long_poll_limit"],
        },
        "operational_profile": profile,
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


def write_manifest_payload(path: Path, payload: JsonDict | mcp_brain_contract.RuntimeState) -> None:
    """Persist one test manifest with the private-file permissions the guard requires."""
    path.write_text(json.dumps(payload), encoding="utf-8")
    path.chmod(0o600)


def write_schema_2_manifest(
    path: Path,
    *,
    active_contract: str = "sha256:active",
    client_contract: str = "sha256:client",
    worker_contract: str = "sha256:worker",
    fingerprint: str | None = None,
    endpoint: str = DEFAULT_LOCAL_MCP_ENDPOINT,
) -> None:
    """Build and persist the canonical schema-2 local MCP guard manifest."""
    path.parent.chmod(0o700)
    write_manifest_payload(
        path,
        schema_2_manifest(
            active_contract=active_contract,
            client_contract=client_contract,
            worker_contract=worker_contract,
            fingerprint=fingerprint,
            endpoint=endpoint,
        ),
    )


def read_manifest_payload(path: Path) -> JsonDict:
    """Read a JSON object for one deliberate manifest tampering test."""
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    assert is_json_dict(payload)
    return payload


def manifest_lease(payload: JsonDict, lease_id: str) -> JsonDict:
    """Return one known lease record for a deliberate manifest mutation."""
    leases = payload.get("leases")
    assert is_json_dict(leases)
    lease = leases.get(lease_id)
    assert is_json_dict(lease)
    return lease


def configure_local_mcp_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    active_contract: str = "sha256:active",
    client_contract: str = "sha256:client",
    worker_contract: str = "sha256:worker",
    endpoint: str = DEFAULT_LOCAL_MCP_ENDPOINT,
) -> Path:
    """Configure one client borrower against the canonical local manifest."""
    tmp_path.chmod(0o700)
    state_path = local_mcp_state_path(tmp_path, endpoint)
    write_schema_2_manifest(
        state_path,
        active_contract=active_contract,
        client_contract=client_contract,
        worker_contract=worker_contract,
        endpoint=endpoint,
    )
    monkeypatch.setenv(LOCAL_MCP_RUNTIME_STATE_ENV, str(state_path))
    monkeypatch.setenv(LOCAL_MCP_RUNTIME_DIR_ENV, str(tmp_path))
    monkeypatch.setenv(LOCAL_MCP_LEASE_ID_ENV, "client")
    monkeypatch.setenv(LOCAL_MCP_WRITE_ENABLED_ENV, "1")
    monkeypatch.setenv(LOCAL_MCP_EXPECTED_ENDPOINT_ENV, endpoint)
    return state_path


def configure_local_mcp_worker(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    worker_contract: str,
) -> Path:
    """Configure one worker borrower with matching active write contracts."""
    state_path = configure_local_mcp_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
        worker_contract=worker_contract,
    )
    monkeypatch.setenv(LOCAL_MCP_WORKER_CONTRACT_ENV, worker_contract)
    return state_path
