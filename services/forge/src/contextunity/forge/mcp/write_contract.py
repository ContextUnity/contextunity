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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, TypeGuard, cast

from contextunity.core.exceptions import register_error
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.lab.core.exceptions import ContextForgeLabError

LOCAL_MCP_RUNTIME_STATE_ENV: Final = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
LOCAL_MCP_RUNTIME_DIR_ENV: Final = "CU_FORGE_LOCAL_MCP_RUNTIME_DIR"
LOCAL_MCP_LEASE_ID_ENV: Final = "CU_FORGE_LOCAL_MCP_LEASE_ID"
LOCAL_MCP_WRITE_ENABLED_ENV: Final = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"
LOCAL_MCP_WORKER_CONTRACT_ENV: Final = "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"
LOCAL_MCP_EXPECTED_ENDPOINT_ENV: Final = "CU_FORGE_LOCAL_MCP_EXPECTED_ENDPOINT"
_MAX_PUBLIC_VALUE_LENGTH: Final = 80
_RUNTIME_STATE_MAX_BYTES: Final = 64 * 1024
_RUNTIME_STATE_SCHEMA: Final = 2
_WORKER_CONTRACT_UNAVAILABLE: Final = "unavailable"


@dataclass(frozen=True, slots=True)
class LocalMcpWriteContractContext:
    """Lease identity supplied explicitly to local in-process write workers."""

    runtime_state_path: Path
    lease_id: str
    runtime_dir: Path | None = field(default=None, compare=False)
    expected_endpoint: str = field(default="", compare=False)


@register_error("MCP_WRITE_CONTRACT_MISMATCH")
class McpWriteContractMismatchError(ContextForgeLabError):
    """A local borrower may read but its write contract is not active."""

    code = "MCP_WRITE_CONTRACT_MISMATCH"
    retryable = True
    remedy = None

    def __init__(
        self,
        *,
        active_pid: int | None = None,
        active_name: str | None = None,
        active_hash: str | None = None,
        client_hash: str | None = None,
        message: str | None = None,
        code: str | None = None,
        **details: object,
    ) -> None:
        if active_pid is None:
            if active_name is not None or active_hash is not None or client_hash is not None:
                raise TypeError("McpWriteContractMismatchError requires all active lease details")
            self.active_pid, self.active_name, self.active_hash, self.client_hash = 0, "", "", ""
            super().__init__(message=message, code=code, **details)
            return
        if active_name is None or active_hash is None or client_hash is None:
            raise TypeError("McpWriteContractMismatchError requires all active lease details")
        self.active_pid, self.active_name = active_pid, active_name
        self.active_hash, self.client_hash = active_hash, client_hash
        message = message or (
            f"Write blocked: active lease is owned by pid {active_pid} ({active_name})"
        )
        details.update(
            active_pid=active_pid,
            active_name=active_name,
            active_hash=active_hash,
            client_hash=client_hash,
        )
        super().__init__(message=message, code=code, **details)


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


def _canonical_state_filename(endpoint: str) -> str:
    """Return the launcher-owned manifest filename for one exact endpoint."""
    suffix = hashlib.sha256(endpoint.encode()).hexdigest()[:16]
    return f"mcp-brain-{suffix}.json"


def _open_private_runtime_dir(runtime_dir: Path) -> int:
    """Open every canonical runtime-directory component without symlink traversal."""
    if not runtime_dir.is_absolute():
        raise McpWriteContractUnavailableError()
    components = runtime_dir.parts[1:]
    if not components or any(component in {".", ".."} for component in components):
        raise McpWriteContractUnavailableError()
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = -1
    try:
        descriptor = os.open("/", flags | getattr(os, "O_CLOEXEC", 0))
        for component in components:
            child = os.open(component, flags | getattr(os, "O_CLOEXEC", 0), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISDIR(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) & 0o077
        ):
            raise McpWriteContractUnavailableError()
    except OSError as error:
        if descriptor >= 0:
            os.close(descriptor)
        raise McpWriteContractUnavailableError() from error
    except McpWriteContractUnavailableError:
        if descriptor >= 0:
            os.close(descriptor)
        raise
    return descriptor


def _private_state(context: LocalMcpWriteContractContext) -> JsonDict:
    """Read one bounded, canonical launcher manifest without symlink traversal."""
    path = context.runtime_state_path
    if not context.expected_endpoint or path.name != _canonical_state_filename(
        context.expected_endpoint
    ):
        raise McpWriteContractUnavailableError()
    if context.runtime_dir is None or path.parent != context.runtime_dir:
        raise McpWriteContractUnavailableError()
    runtime_dir = _open_private_runtime_dir(context.runtime_dir)
    descriptor = -1
    try:
        descriptor = os.open(
            path.name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0),
            dir_fd=runtime_dir,
        )
    except OSError as error:
        raise McpWriteContractUnavailableError() from error
    finally:
        os.close(runtime_dir)
    try:
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) & 0o077
            or metadata.st_size > _RUNTIME_STATE_MAX_BYTES
        ):
            raise McpWriteContractUnavailableError()
        with os.fdopen(descriptor, "rb") as state_file:
            descriptor = -1
            encoded = state_file.read(_RUNTIME_STATE_MAX_BYTES + 1)
        if len(encoded) > _RUNTIME_STATE_MAX_BYTES:
            raise McpWriteContractUnavailableError()
        raw: object = json.loads(encoded)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        raise McpWriteContractUnavailableError() from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if not is_json_dict(raw):
        raise McpWriteContractUnavailableError()
    if raw.get("schema") != _RUNTIME_STATE_SCHEMA:
        raise McpWriteContractUnavailableError()
    if raw.get("endpoint") != context.expected_endpoint:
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
    runtime_dir = os.environ.get(LOCAL_MCP_RUNTIME_DIR_ENV, "")
    lease_id = os.environ.get(LOCAL_MCP_LEASE_ID_ENV, "")
    expected_endpoint = os.environ.get(LOCAL_MCP_EXPECTED_ENDPOINT_ENV, "")
    if not state_path and not runtime_dir and not lease_id and not expected_endpoint:
        return None
    if not state_path or not runtime_dir or not lease_id or not expected_endpoint:
        raise McpWriteContractUnavailableError()
    return LocalMcpWriteContractContext(
        runtime_state_path=Path(state_path),
        runtime_dir=Path(runtime_dir),
        lease_id=lease_id,
        expected_endpoint=expected_endpoint,
    )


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

    state = _private_state(context)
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
    state = _private_state(context)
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
    "LOCAL_MCP_EXPECTED_ENDPOINT_ENV",
    "LOCAL_MCP_RUNTIME_STATE_ENV",
    "LOCAL_MCP_RUNTIME_DIR_ENV",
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
