"""Persisted-document compatibility contract for local MCP Brain leases."""

from __future__ import annotations

import hashlib
import json
from typing import Literal, NotRequired, Protocol, TypedDict

from pydantic import TypeAdapter

STATE_SCHEMA = 2
WRITE_CONTRACT_UNAVAILABLE = "unavailable"


class LeaseRecord(TypedDict):
    pid: int
    process_identity: str
    write_contract: NotRequired[str]
    worker_contract: NotRequired[str]
    client_name: NotRequired[str]
    acquired_order: NotRequired[int]


class CapacityState(TypedDict):
    global_limit: int
    heavy_limit: int
    long_poll_limit: int


class OperationalProfile(CapacityState):
    code_map_refresh_quiet_delay_ms: int
    code_map_refresh_max_delay_ms: int
    jobs_idle_poll_ms: int
    code_map_cache_reuse_enabled: bool


class RuntimeState(TypedDict):
    schema: int
    endpoint: str
    fingerprint: str
    capacity: CapacityState
    pid: int
    process_identity: str
    leases: dict[str, LeaseRecord]
    lease_sequence: NotRequired[int]
    operational_profile: OperationalProfile


RUNTIME_STATE_ADAPTER = TypeAdapter(RuntimeState)


class BrainRuntimeInspection(TypedDict):
    endpoint: str
    manifest_path: str
    validation: Literal["missing", "valid"]
    managed_identity: str | None
    borrower_identities: tuple[str, ...]
    linked_process_identities: tuple[str, ...]


class Process(Protocol):
    pid: int
    returncode: int | None

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def persisted_document_contract_token() -> dict[str, str]:
    """Return the exact persisted-document compatibility boundary for one writer lease."""
    from contextunity.core.cell_source import CELL_SOURCE_COMMAND_SCHEMA, CELL_SOURCE_DELETE_SCHEMA
    from contextunity.forge.documentation.models import FORGE_DOCUMENT_RECORD_SCHEMA
    from contextunity.forge.documentation.normalization import (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID,
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
    )

    return {
        "cell_source_command_schema": CELL_SOURCE_COMMAND_SCHEMA,
        "cell_source_delete_schema": CELL_SOURCE_DELETE_SCHEMA,
        "forge_document_record_schema": FORGE_DOCUMENT_RECORD_SCHEMA,
        "normalization_profile_id": DOCUMENTATION_NORMALIZATION_PROFILE_ID,
        "normalization_profile_version": DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
    }


def runtime_fingerprint() -> str:
    """Hash only the persisted Forge document contract required for writer compatibility."""
    try:
        payload = {
            "contract": "local-mcp-write/v1",
            "persisted_document_contract": persisted_document_contract_token(),
        }
    except Exception:
        return WRITE_CONTRACT_UNAVAILABLE
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def local_mcp_forge_worker_fingerprint() -> str:
    """Return the semantic token required by one local Forge jobs-worker lease."""
    try:
        from contextunity.forge.mcp.write_contract import local_mcp_forge_worker_fingerprint as worker_fingerprint

        return worker_fingerprint()
    except Exception:
        return WRITE_CONTRACT_UNAVAILABLE


def runtime_write_contract_fingerprint() -> str:
    """Return the current local write-contract fingerprint for supervised workers."""
    return runtime_fingerprint()
