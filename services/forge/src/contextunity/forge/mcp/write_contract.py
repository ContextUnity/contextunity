"""Fail-closed local-stdio MCP write-contract admission.

The local MCP launcher owns the private Brain lease manifest.  Forge receives
only the manifest path and its own lease id through inherited process
configuration, then re-checks eligibility immediately before a mutation.  No
remote MCP transport opts into this guard.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TypeGuard, cast

from contextunity.core.exceptions import register_error
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.lab.core.exceptions import ContextForgeLabError

LOCAL_MCP_RUNTIME_STATE_ENV: Final = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
LOCAL_MCP_LEASE_ID_ENV: Final = "CU_FORGE_LOCAL_MCP_LEASE_ID"
LOCAL_MCP_WRITE_ENABLED_ENV: Final = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"
LOCAL_MCP_WORKER_CONTRACT_ENV: Final = "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"
_MAX_PUBLIC_VALUE_LENGTH: Final = 80
_RUNTIME_STATE_SCHEMA: Final = 2
_WORKER_CONTRACT_UNAVAILABLE: Final = "unavailable"


@dataclass(frozen=True, slots=True)
class LocalMcpWriteContractContext:
    """Lease identity supplied explicitly to local in-process write workers."""

    runtime_state_path: Path
    lease_id: str


@register_error("MCP_WRITE_CONTRACT_MISMATCH")
class McpWriteContractMismatchError(ContextForgeLabError):
    """A local borrower may read but its write contract is not active."""

    code = "MCP_WRITE_CONTRACT_MISMATCH"
    retryable = True
    remedy = None

    def __init__(
        self,
        *,
        active_pid: int,
        active_name: str,
        active_hash: str,
        client_hash: str,
    ) -> None:
        self.active_pid = active_pid
        self.active_name = active_name
        self.active_hash = active_hash
        self.client_hash = client_hash
        super().__init__(
            f"Write blocked: active lease is owned by pid {active_pid} ({active_name})",
            active_pid=active_pid,
            active_name=active_name,
            active_hash=active_hash,
            client_hash=client_hash,
        )


@register_error("MCP_WRITE_CONTRACT_UNAVAILABLE")
class McpWriteContractUnavailableError(ContextForgeLabError):
    """The local lease state cannot safely authorize a mutation."""

    code = "MCP_WRITE_CONTRACT_UNAVAILABLE"
    retryable = True
    remedy = "Retry after the local MCP lease state is restored."
    message = "Local MCP write contract is unavailable"


def _bounded_string(value: object, *, fallback: str = "unknown") -> str:
    """Return one printable, bounded field suitable for an MCP error."""
    if not isinstance(value, str):
        return fallback
    normalized = "".join(character for character in value if character.isprintable()).strip()
    return normalized[:_MAX_PUBLIC_VALUE_LENGTH] or fallback


def _is_integer(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _private_state(path: Path) -> JsonDict:
    """Read one launcher-owned private JSON manifest without following symlinks."""
    if not path.is_absolute():
        raise McpWriteContractUnavailableError()
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0),
        )
    except OSError as error:
        raise McpWriteContractUnavailableError() from error
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) & 0o077
        ):
            raise McpWriteContractUnavailableError()
        with os.fdopen(descriptor, encoding="utf-8") as state_file:
            raw: object = json.load(state_file)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        raise McpWriteContractUnavailableError() from error
    if not is_json_dict(raw):
        raise McpWriteContractUnavailableError()
    if raw.get("schema") != _RUNTIME_STATE_SCHEMA:
        raise McpWriteContractUnavailableError()
    return raw


def _lease_records(state: JsonDict) -> dict[str, JsonDict]:
    raw = state.get("leases")
    if not is_json_dict(raw):
        raise McpWriteContractUnavailableError()
    records: dict[str, JsonDict] = {}
    for lease_id, record in raw.items():
        if not is_json_dict(record):
            raise McpWriteContractUnavailableError()
        if isinstance(record.get("pid"), bool) or isinstance(record.get("acquired_order"), bool):
            raise McpWriteContractUnavailableError()
        records[lease_id] = record
    return records


def _process_identity(pid: int) -> str | None:
    """Return the PID-reuse-safe identity used by the launcher manifest."""
    try:
        process_stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    _head, separator, tail = process_stat.rpartition(")")
    if not separator:
        return None
    fields = tail.split()
    if len(fields) <= 19:
        return None
    return f"{pid}:{fields[19]}"


def _live_lease_records(state: JsonDict) -> dict[str, JsonDict]:
    records = _lease_records(state)
    live: dict[str, JsonDict] = {}
    for lease_id, record in records.items():
        pid = record.get("pid")
        identity = record.get("process_identity")
        if _is_integer(pid) and pid > 0 and isinstance(identity, str):
            if _process_identity(pid) == identity:
                live[lease_id] = record
    return live


def _validate_capacity(state: JsonDict) -> None:
    capacity = state.get("capacity")
    if not is_json_dict(capacity):
        raise McpWriteContractUnavailableError()
    global_limit = capacity.get("global_limit")
    heavy_limit = capacity.get("heavy_limit")
    long_poll_limit = capacity.get("long_poll_limit")
    if (
        not _is_integer(global_limit)
        or not 1 <= global_limit <= 64
        or not _is_integer(heavy_limit)
        or not 1 <= heavy_limit <= global_limit
        or not _is_integer(long_poll_limit)
        or not 1 <= long_poll_limit <= global_limit
    ):
        raise McpWriteContractUnavailableError()


def _validate_operational_profile(state: JsonDict) -> None:
    """Require the launcher-owned immutable profile before authorizing a write."""
    profile = state.get("operational_profile")
    if not is_json_dict(profile):
        raise McpWriteContractUnavailableError()
    for name in (
        "global_limit",
        "heavy_limit",
        "long_poll_limit",
        "code_map_refresh_quiet_delay_ms",
        "code_map_refresh_max_delay_ms",
        "jobs_idle_poll_ms",
    ):
        if not _is_integer(profile.get(name)):
            raise McpWriteContractUnavailableError()
    if not isinstance(profile.get("code_map_cache_reuse_enabled"), bool):
        raise McpWriteContractUnavailableError()
    capacity = state.get("capacity")
    capacity_names = ("global_limit", "heavy_limit", "long_poll_limit")
    if not is_json_dict(capacity) or any(
        profile.get(name) != capacity.get(name) for name in capacity_names
    ):
        raise McpWriteContractUnavailableError()
    global_limit = cast(int, profile["global_limit"])
    heavy_limit = cast(int, profile["heavy_limit"])
    long_poll_limit = cast(int, profile["long_poll_limit"])
    quiet_delay = cast(int, profile["code_map_refresh_quiet_delay_ms"])
    max_delay = cast(int, profile["code_map_refresh_max_delay_ms"])
    idle_poll = cast(int, profile["jobs_idle_poll_ms"])
    if (
        global_limit < 1
        or heavy_limit < 1
        or heavy_limit > global_limit
        or long_poll_limit < 1
        or long_poll_limit > global_limit
        or quiet_delay < 0
        or quiet_delay > max_delay
        or idle_poll < 1
    ):
        raise McpWriteContractUnavailableError()


def _lease_order(lease_id: str, record: JsonDict) -> tuple[int, str]:
    acquired_order = record.get("acquired_order")
    if isinstance(acquired_order, bool):
        raise McpWriteContractUnavailableError()
    order = acquired_order if isinstance(acquired_order, int) and acquired_order >= 0 else 0
    return order, lease_id


def _active_holder(leases: dict[str, JsonDict], active_hash: str) -> tuple[str, JsonDict] | None:
    matching = [
        (lease_id, record)
        for lease_id, record in leases.items()
        if _bounded_string(record.get("write_contract"), fallback="") == active_hash
    ]
    candidates = matching or list(leases.items())
    if not candidates:
        return None
    return min(candidates, key=lambda item: _lease_order(*item))


def _context_from_environment() -> LocalMcpWriteContractContext | None:
    """Build the Forge-subprocess context; no variables means no local MCP guard."""
    state_path = os.environ.get(LOCAL_MCP_RUNTIME_STATE_ENV, "")
    lease_id = os.environ.get(LOCAL_MCP_LEASE_ID_ENV, "")
    if not state_path and not lease_id:
        return None
    if not state_path or not lease_id:
        raise McpWriteContractUnavailableError()
    return LocalMcpWriteContractContext(runtime_state_path=Path(state_path), lease_id=lease_id)


def local_mcp_forge_worker_fingerprint() -> str:
    """Return the semantic Forge maintenance-worker contract token."""
    try:
        from contextunity.core.cell_source import (
            CELL_SOURCE_COMMAND_SCHEMA,
            CELL_SOURCE_DELETE_SCHEMA,
        )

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

        payload = {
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
    except Exception:
        return _WORKER_CONTRACT_UNAVAILABLE
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _authorized_contract_hash(context: LocalMcpWriteContractContext) -> str:
    """Validate one explicit local lease context and return its active contract hash."""
    if not context.lease_id:
        raise McpWriteContractUnavailableError()

    state = _private_state(context.runtime_state_path)
    _validate_capacity(state)
    _validate_operational_profile(state)
    active_hash = _bounded_string(state.get("fingerprint"), fallback="")
    leases = _live_lease_records(state)
    borrower = leases.get(context.lease_id)
    if borrower is None:
        raise McpWriteContractUnavailableError()
    client_hash = _bounded_string(borrower.get("write_contract"), fallback="unavailable")
    if not active_hash or active_hash == "unavailable" or client_hash == "unavailable":
        raise McpWriteContractUnavailableError()
    if client_hash == active_hash:
        return client_hash

    holder = _active_holder(leases, active_hash)
    if holder is None:
        raise McpWriteContractUnavailableError()
    _active_lease_id, active = holder
    active_pid = active.get("pid")
    if not _is_integer(active_pid) or active_pid < 1:
        raise McpWriteContractUnavailableError()
    raise McpWriteContractMismatchError(
        active_pid=active_pid,
        active_name=_bounded_string(active.get("client_name")),
        active_hash=active_hash or "unavailable",
        client_hash=client_hash,
    )


def _authorized_worker_contract(context: LocalMcpWriteContractContext, inherited_token: str) -> str:
    """Authorize only the worker token bound to this live private lease."""
    _authorized_contract_hash(context)
    state = _private_state(context.runtime_state_path)
    borrower = _live_lease_records(state).get(context.lease_id)
    if borrower is None:
        raise McpWriteContractUnavailableError()
    lease_token = borrower.get("worker_contract")
    current_token = local_mcp_forge_worker_fingerprint()
    if (
        not isinstance(lease_token, str)
        or lease_token != inherited_token
        or current_token == _WORKER_CONTRACT_UNAVAILABLE
        or lease_token != current_token
    ):
        raise McpWriteContractUnavailableError()
    return current_token


def require_local_mcp_write_contract(
    context: LocalMcpWriteContractContext | None = None,
) -> str | None:
    """Authorize a local MCP mutation from explicit or inherited lease context.

    Explicit context is used by in-process CLI workers. Forge subprocesses
    derive it from their inherited process environment. Absent local context
    preserves the authority path for CLI, HTTP, and worker invocations.
    """
    local_context = context if context is not None else _context_from_environment()
    if local_context is None:
        return
    return _authorized_contract_hash(local_context)


def require_inherited_local_mcp_write_contract() -> str:
    """Require a complete inherited worker contract and return its active fingerprint."""
    local_context = _context_from_environment()
    if local_context is None or os.environ.get(LOCAL_MCP_WRITE_ENABLED_ENV) != "1":
        raise McpWriteContractUnavailableError()
    return _authorized_contract_hash(local_context)


def require_inherited_local_mcp_worker_contract() -> str:
    """Require the lease-local semantic token before Forge worker activity."""
    local_context = _context_from_environment()
    inherited_token = os.environ.get(LOCAL_MCP_WORKER_CONTRACT_ENV, "")
    if local_context is None or os.environ.get(LOCAL_MCP_WRITE_ENABLED_ENV) != "1":
        raise McpWriteContractUnavailableError()
    return _authorized_worker_contract(local_context, inherited_token)


__all__ = [
    "LOCAL_MCP_LEASE_ID_ENV",
    "LOCAL_MCP_RUNTIME_STATE_ENV",
    "LOCAL_MCP_WORKER_CONTRACT_ENV",
    "LOCAL_MCP_WRITE_ENABLED_ENV",
    "LocalMcpWriteContractContext",
    "McpWriteContractMismatchError",
    "McpWriteContractUnavailableError",
    "local_mcp_forge_worker_fingerprint",
    "require_inherited_local_mcp_write_contract",
    "require_inherited_local_mcp_worker_contract",
    "require_local_mcp_write_contract",
]
