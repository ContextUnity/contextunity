"""Fail-closed local-stdio MCP write-contract admission.

The local MCP launcher owns the private Brain lease manifest.  Forge receives
only the manifest path and its own lease id through inherited process
configuration, then re-checks eligibility immediately before a mutation.  No
remote MCP transport opts into this guard.
"""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from contextunity.core.exceptions import register_error
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.lab.core.exceptions import ContextForgeLabError

LOCAL_MCP_RUNTIME_STATE_ENV: Final = "CU_FORGE_LOCAL_MCP_RUNTIME_STATE"
LOCAL_MCP_LEASE_ID_ENV: Final = "CU_FORGE_LOCAL_MCP_LEASE_ID"
LOCAL_MCP_WRITE_ENABLED_ENV: Final = "CU_FORGE_LOCAL_MCP_WRITE_ENABLED"
_MAX_PUBLIC_VALUE_LENGTH: Final = 80
_RUNTIME_STATE_SCHEMA: Final = 2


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
        if isinstance(pid, int) and pid > 0 and isinstance(identity, str):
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
        not isinstance(global_limit, int)
        or not 1 <= global_limit <= 64
        or not isinstance(heavy_limit, int)
        or not 1 <= heavy_limit <= global_limit
        or not isinstance(long_poll_limit, int)
        or not 1 <= long_poll_limit <= global_limit
    ):
        raise McpWriteContractUnavailableError()


def _lease_order(lease_id: str, record: JsonDict) -> tuple[int, str]:
    acquired_order = record.get("acquired_order")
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


def _authorized_contract_hash(context: LocalMcpWriteContractContext) -> str:
    """Validate one explicit local lease context and return its active contract hash."""
    if not context.lease_id:
        raise McpWriteContractUnavailableError()

    state = _private_state(context.runtime_state_path)
    _validate_capacity(state)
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
    if not isinstance(active_pid, int) or active_pid < 1:
        raise McpWriteContractUnavailableError()
    raise McpWriteContractMismatchError(
        active_pid=active_pid,
        active_name=_bounded_string(active.get("client_name")),
        active_hash=active_hash or "unavailable",
        client_hash=client_hash,
    )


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


__all__ = [
    "LOCAL_MCP_LEASE_ID_ENV",
    "LOCAL_MCP_RUNTIME_STATE_ENV",
    "LOCAL_MCP_WRITE_ENABLED_ENV",
    "LocalMcpWriteContractContext",
    "McpWriteContractMismatchError",
    "McpWriteContractUnavailableError",
    "require_inherited_local_mcp_write_contract",
    "require_local_mcp_write_contract",
]
