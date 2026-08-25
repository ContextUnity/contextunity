"""Lease-local Forge worker semantic-token regressions."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

_STATE_ENV = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
_LEASE_ENV = "CU_FORGE_LOCAL_MCP_LEASE_ID"
_WRITE_ENABLED_ENV = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"
_WORKER_CONTRACT_ENV = "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"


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


def _configure_local_worker(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    worker_contract: str,
) -> Path:
    pid = os.getpid()
    process_identity = _current_process_identity()
    state_path = tmp_path / "mcp-brain.json"
    state_path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "sha256:matching",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": _operational_profile(),
                "pid": 7001,
                "process_identity": "brain-7001",
                "leases": {
                    "active": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "cursor-agent",
                        "write_contract": "sha256:matching",
                        "acquired_order": 1,
                    },
                    "client": {
                        "pid": pid,
                        "process_identity": process_identity,
                        "client_name": "pi",
                        "write_contract": "sha256:matching",
                        "worker_contract": worker_contract,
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
    monkeypatch.setenv(_WORKER_CONTRACT_ENV, worker_contract)
    return state_path


def _worker_token_payload() -> dict[str, object]:
    from contextunity.core.cell_source import CELL_SOURCE_COMMAND_SCHEMA, CELL_SOURCE_DELETE_SCHEMA

    from contextunity.forge.documentation.models import FORGE_DOCUMENT_RECORD_SCHEMA
    from contextunity.forge.documentation.normalization import (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID,
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
    )
    from contextunity.forge.jobs.repository_contract import (
        FORGE_JOBS_CLAIM_LEASE_PROTOCOL,
        FORGE_JOBS_SCHEMA,
    )
    from contextunity.forge.jobs.worker import FORGE_MAINTENANCE_HANDLER_PROTOCOL
    from contextunity.forge.workspace.code_map.index_inventory import INDEX_VERSION
    from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION

    return {
        "code_map_index_version": INDEX_VERSION,
        "code_map_schema_version": SCHEMA_VERSION,
        "forge_jobs_claim_lease_protocol": FORGE_JOBS_CLAIM_LEASE_PROTOCOL,
        "forge_jobs_schema": FORGE_JOBS_SCHEMA,
        "forge_maintenance_handler_protocol": FORGE_MAINTENANCE_HANDLER_PROTOCOL,
        "persisted_document_contract": {
            "cell_source_command_schema": CELL_SOURCE_COMMAND_SCHEMA,
            "cell_source_delete_schema": CELL_SOURCE_DELETE_SCHEMA,
            "forge_document_record_schema": FORGE_DOCUMENT_RECORD_SCHEMA,
            "normalization_profile_id": DOCUMENTATION_NORMALIZATION_PROFILE_ID,
            "normalization_profile_version": DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
        },
    }


def _worker_token(payload: dict[str, object]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(serialized).hexdigest()}"


def test_worker_fingerprint_hashes_the_exact_semantic_descriptor() -> None:
    from contextunity.forge.mcp import write_contract

    payload = _worker_token_payload()

    assert set(payload) == {
        "code_map_index_version",
        "code_map_schema_version",
        "forge_jobs_schema",
        "forge_jobs_claim_lease_protocol",
        "forge_maintenance_handler_protocol",
        "persisted_document_contract",
    }
    assert write_contract.local_mcp_forge_worker_fingerprint() == _worker_token(payload)


@pytest.mark.parametrize("component", ("index_version", "schema_version"))
def test_worker_fingerprint_changes_for_each_persisted_code_map_component(
    monkeypatch: pytest.MonkeyPatch,
    component: str,
) -> None:
    from contextunity.forge.mcp import write_contract
    from contextunity.forge.workspace.code_map import index_inventory, index_schema

    baseline = write_contract.local_mcp_forge_worker_fingerprint()
    if component == "index_version":
        monkeypatch.setattr(index_inventory, "INDEX_VERSION", "mutated-index-version")
    else:
        monkeypatch.setattr(index_schema, "SCHEMA_VERSION", "mutated-schema-version")

    assert write_contract.local_mcp_forge_worker_fingerprint() != baseline


@pytest.mark.parametrize("component", ("index_version", "schema_version"))
def test_worker_rejects_code_map_contract_drift_before_readiness_lock_claim_or_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    component: str,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    from contextunity.forge.mcp import write_contract
    from contextunity.forge.workspace.code_map import index_inventory, index_schema

    _configure_local_worker(
        monkeypatch,
        tmp_path,
        worker_contract=write_contract.local_mcp_forge_worker_fingerprint(),
    )
    if component == "index_version":
        monkeypatch.setattr(index_inventory, "INDEX_VERSION", "mutated-index-version")
    else:
        monkeypatch.setattr(index_schema, "SCHEMA_VERSION", "mutated-schema-version")
    def fail_if_called(*_args: object, **_kwargs: object) -> None:
        pytest.fail("drifted worker must reject before activation, lock, claim, or work")

    from contextunity.cli.local import activation

    from contextunity.forge.jobs import worker

    monkeypatch.setattr(activation, "activate_local_service_config", fail_if_called)
    monkeypatch.setattr(worker, "run_worker", fail_if_called)

    with pytest.raises(write_contract.McpWriteContractUnavailableError):
        forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.0)


def test_inherited_worker_contract_requires_and_returns_active_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        require_inherited_local_mcp_write_contract,
    )

    _configure_local_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    assert require_inherited_local_mcp_write_contract() == "sha256:matching"

    monkeypatch.delenv(_LEASE_ENV)
    with pytest.raises(McpWriteContractUnavailableError):
        require_inherited_local_mcp_write_contract()


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        ("missing", "sha256:worker"),
        ("forged", "sha256:worker"),
        ("stale", "sha256:replacement"),
        ("mismatched", "sha256:replacement"),
    ],
)
def test_inherited_worker_contract_rejects_invalid_lease_or_semantic_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    expected: str,
) -> None:
    from contextunity.forge.mcp import write_contract

    state_path = _configure_local_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    monkeypatch.setattr(write_contract, "local_mcp_forge_worker_fingerprint", lambda: expected)
    if mutation == "missing":
        monkeypatch.delenv(_WORKER_CONTRACT_ENV)
    elif mutation == "forged":
        monkeypatch.setenv(_WORKER_CONTRACT_ENV, "sha256:forged")
    elif mutation == "stale":
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        payload["leases"]["client"]["worker_contract"] = "sha256:stale"
        state_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(write_contract.McpWriteContractUnavailableError):
        write_contract.require_inherited_local_mcp_worker_contract()


def test_inherited_worker_contract_returns_the_matching_semantic_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import write_contract

    _configure_local_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    monkeypatch.setattr(
        write_contract,
        "local_mcp_forge_worker_fingerprint",
        lambda: "sha256:worker",
    )

    assert write_contract.require_inherited_local_mcp_worker_contract() == "sha256:worker"
