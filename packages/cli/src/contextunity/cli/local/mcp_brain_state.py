"""Bounded local MCP Brain manifest and lease-state persistence."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import uuid
from pathlib import Path

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local.mcp_brain_contract import (
    RUNTIME_STATE_ADAPTER,
    STATE_SCHEMA,
    WRITE_CONTRACT_UNAVAILABLE,
    BrainRuntimeInspection,
    CapacityState,
    LeaseRecord,
    OperationalProfile,
    RuntimeState,
)
from pydantic import ValidationError

_RUNTIME_STATE_MAX_BYTES = 64 * 1024
_RUNTIME_STATE_MAX_LEASES = 64


class PublishedStateSyncError(RuntimeError):
    """Report a published state whose containing directory did not synchronize."""

    def __init__(self, state_name: str, identity: tuple[int, int]) -> None:
        super().__init__("Local MCP Brain runtime state was published but directory sync failed")
        self.state_name = state_name
        self.identity = identity


def endpoint_slug(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def runtime_state_path(endpoint: str, *, runtime_dir: Path) -> Path:
    """Return the manifest path for one dedicated MCP Brain endpoint."""
    return runtime_dir / f"mcp-brain-{endpoint_slug(endpoint)}.json"


def local_mcp_platform_secret(endpoint: str, *, runtime_dir: Path) -> str:
    """Return one generated mode-0600 signing secret scoped to this managed runtime."""
    path = runtime_dir / f"mcp-brain-{endpoint_slug(endpoint)}.secret"
    with _runtime_files.RuntimeDirectory.open(runtime_dir) as runtime_directory:
        with _runtime_files.RuntimeLock(path.with_suffix(".secret.lock"), runtime_directory=runtime_directory):
            try:
                descriptor = runtime_directory.open_file(path.name, os.O_RDONLY)
            except FileNotFoundError:
                secret = secrets.token_urlsafe(48)
                descriptor = runtime_directory.open_file(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                try:
                    encoded_secret = secret.encode()
                    _ = os.write(descriptor, encoded_secret)
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
                runtime_directory.fsync()
                return secret
            with os.fdopen(descriptor, encoding="utf-8") as secret_file:
                secret = secret_file.read().strip()
            if len(secret) < 48:
                raise RuntimeError("Local MCP runtime signing secret is invalid")
            return secret


def lock_path(endpoint: str, *, runtime_dir: Path) -> Path:
    return runtime_state_path(endpoint, runtime_dir=runtime_dir).with_suffix(".lock")


def process_identity(pid: int) -> str | None:
    """Return a PID-reuse-safe Linux process identity."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except (OSError, ValueError):
        return None
    _head, separator, tail = stat.rpartition(")")
    if not separator:
        return None
    fields = tail.split()
    if len(fields) <= 19:
        return None
    return f"{pid}:{fields[19]}"


def process_name(pid: int) -> str:
    """Return a bounded non-secret process label for an active lease holder."""
    try:
        value = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"
    normalized = "".join(character for character in value if character.isprintable()).strip()
    return normalized[:64] or "unknown"


def runtime_capacity_state() -> CapacityState:
    """Return resolved non-secret limits that all borrowers must share."""
    from contextunity.cli.config import get_cli_config

    forge = get_cli_config().forge
    return {
        "global_limit": forge.mcp_capacity_global,
        "heavy_limit": forge.mcp_capacity_heavy,
        "long_poll_limit": forge.mcp_capacity_long_poll,
    }


def runtime_operational_profile() -> OperationalProfile:
    """Return the startup profile owned by one managed Brain runtime."""
    from contextunity.cli.config import get_cli_config

    forge = get_cli_config().forge
    return {
        "global_limit": forge.mcp_capacity_global,
        "heavy_limit": forge.mcp_capacity_heavy,
        "long_poll_limit": forge.mcp_capacity_long_poll,
        "code_map_refresh_quiet_delay_ms": forge.code_map_refresh_quiet_delay_ms,
        "code_map_refresh_max_delay_ms": forge.code_map_refresh_max_delay_ms,
        "jobs_idle_poll_ms": forge.jobs_idle_poll_ms,
        "code_map_cache_reuse_enabled": forge.code_map_cache_reuse_enabled,
    }


def runtime_operational_env(endpoint: str, *, runtime_dir: Path) -> dict[str, str]:
    """Return the active runtime-owned profile for Forge children joining its lease."""
    state = read_state(runtime_state_path(endpoint, runtime_dir=runtime_dir))
    if state is None:
        raise RuntimeError("Local MCP runtime operational profile is unavailable")
    profile = state["operational_profile"]
    return {
        "CU_FORGE_MCP_CAPACITY_GLOBAL": str(profile["global_limit"]),
        "CU_FORGE_MCP_CAPACITY_HEAVY": str(profile["heavy_limit"]),
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": str(profile["long_poll_limit"]),
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": str(profile["code_map_refresh_quiet_delay_ms"]),
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": str(profile["code_map_refresh_max_delay_ms"]),
        "CU_FORGE_JOBS_IDLE_POLL_MS": str(profile["jobs_idle_poll_ms"]),
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "1" if profile["code_map_cache_reuse_enabled"] else "0",
    }


def validate_operational_profile(state: RuntimeState) -> None:
    """Reject malformed or internally inconsistent runtime-owned settings."""
    profile = state["operational_profile"]
    capacity = state["capacity"]
    if (
        profile["global_limit"] != capacity["global_limit"]
        or profile["heavy_limit"] != capacity["heavy_limit"]
        or profile["long_poll_limit"] != capacity["long_poll_limit"]
        or not 1 <= profile["global_limit"] <= 64
        or not 1 <= profile["heavy_limit"] <= profile["global_limit"]
        or not 1 <= profile["long_poll_limit"] <= profile["global_limit"]
        or not 0 <= profile["code_map_refresh_quiet_delay_ms"] <= profile["code_map_refresh_max_delay_ms"]
        or profile["jobs_idle_poll_ms"] < 1
    ):
        raise RuntimeError("Local MCP Brain runtime operational profile is invalid")


def read_state(
    path: Path,
    *,
    legacy_capacity: CapacityState | None = None,
    runtime_directory: _runtime_files.RuntimeDirectory | None = None,
) -> RuntimeState | None:
    if not _runtime_files.is_runtime_state_name(path.name):
        raise RuntimeError("Local MCP runtime state filename is invalid")
    try:
        if runtime_directory is None:
            with _runtime_files.RuntimeDirectory.open(path.parent) as opened_directory:
                return _read_state(path, opened_directory)
        return _read_state(path, runtime_directory)
    except FileNotFoundError:
        return None


def _read_state(path: Path, runtime_directory: _runtime_files.RuntimeDirectory) -> RuntimeState:
    descriptor = runtime_directory.open_file(path.name, os.O_RDONLY)
    try:
        with os.fdopen(descriptor, "rb") as state_file:
            raw_state = state_file.read(_RUNTIME_STATE_MAX_BYTES + 1)
    except (OSError, ValidationError) as error:
        raise RuntimeError("Local MCP Brain runtime state is invalid") from error
    if len(raw_state) > _RUNTIME_STATE_MAX_BYTES:
        raise RuntimeError("Local MCP Brain runtime state exceeds its byte limit")
    try:
        state = RUNTIME_STATE_ADAPTER.validate_json(raw_state, strict=True)
    except ValidationError as error:
        raise RuntimeError("Local MCP Brain runtime state is invalid") from error
    if state["schema"] != STATE_SCHEMA:
        raise RuntimeError("Local MCP Brain runtime state schema is unsupported")
    if len(state["leases"]) > _RUNTIME_STATE_MAX_LEASES:
        raise RuntimeError("Local MCP Brain runtime state exceeds its lease limit")
    validate_operational_profile(state)
    sequence = state.get("lease_sequence")
    incomplete_lease_state = (
        not isinstance(sequence, int)
        or sequence < 0
        or any(
            not isinstance(lease.get("write_contract"), str)
            or not isinstance(lease.get("worker_contract"), str)
            or not isinstance(lease.get("client_name"), str)
            or not isinstance(lease.get("acquired_order"), int)
            or int(lease.get("acquired_order", 0)) < 1
            for lease in state["leases"].values()
        )
    )
    if incomplete_lease_state:
        state["fingerprint"] = WRITE_CONTRACT_UNAVAILABLE
        for order, (_lease_id, lease) in enumerate(state["leases"].items(), start=1):
            lease["write_contract"] = WRITE_CONTRACT_UNAVAILABLE
            lease["worker_contract"] = WRITE_CONTRACT_UNAVAILABLE
            lease["client_name"] = process_name(lease["pid"])
            lease["acquired_order"] = order
        state["lease_sequence"] = len(state["leases"])
    return state


def inspect_brain_runtime(endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
    """Return a bounded non-secret process projection for reset admission."""
    path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    state = read_state(path)
    if state is None:
        return {
            "endpoint": endpoint,
            "manifest_path": str(path),
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        }
    if state["endpoint"] != endpoint:
        raise RuntimeError("Local MCP Brain runtime endpoint is ambiguous")
    marker = str(path).encode()
    linked: set[str] = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            environment = (entry / "environ").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError as error:
            raise RuntimeError("Local MCP process inspection is incomplete") from error
        if any(value == b"CU_LOCAL_MCP_RUNTIME_STATE=" + marker for value in environment):
            identity = process_identity(int(entry.name))
            if identity is None:
                raise RuntimeError("Local MCP linked process identity is unavailable")
            linked.add(identity)
    return {
        "endpoint": endpoint,
        "manifest_path": str(path),
        "validation": "valid",
        "managed_identity": state["process_identity"],
        "borrower_identities": tuple(lease["process_identity"] for lease in state["leases"].values()),
        "linked_process_identities": tuple(sorted(linked)),
    }


def write_state(
    path: Path,
    state: RuntimeState,
    *,
    runtime_directory: _runtime_files.RuntimeDirectory | None = None,
    expected_current_identity: tuple[int, int] | None = None,
) -> None:
    if not _runtime_files.is_runtime_state_name(path.name):
        raise RuntimeError("Local MCP runtime state filename is invalid")
    encoded_state = json.dumps(state, sort_keys=True).encode()
    if len(encoded_state) > _RUNTIME_STATE_MAX_BYTES:
        raise RuntimeError("Local MCP Brain runtime state exceeds its byte limit")
    if runtime_directory is None:
        with _runtime_files.RuntimeDirectory.open(path.parent) as opened_directory:
            _write_state(path.name, encoded_state, opened_directory, expected_current_identity)
        return
    _write_state(path.name, encoded_state, runtime_directory, expected_current_identity)


def _write_state(
    state_name: str,
    encoded_state: bytes,
    runtime_directory: _runtime_files.RuntimeDirectory,
    expected_current_identity: tuple[int, int] | None,
) -> None:
    temporary_name = f".{state_name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    descriptor = runtime_directory.open_file(temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    temporary_identity: tuple[int, int] | None = None
    try:
        temporary_identity = (metadata := os.fstat(descriptor)).st_dev, metadata.st_ino
        written = os.write(descriptor, encoded_state)
        if written != len(encoded_state):
            raise RuntimeError("Local MCP Brain runtime state write was incomplete")
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        if expected_current_identity is not None:
            if runtime_directory.file_identity(state_name) != expected_current_identity:
                raise RuntimeError("Local MCP Brain runtime state changed before restoration")
        runtime_directory.replace_file(temporary_name, state_name)
        published_identity = runtime_directory.file_identity(state_name)
        try:
            runtime_directory.fsync()
        except OSError as error:
            raise PublishedStateSyncError(state_name, published_identity) from error
    except BaseException:
        if descriptor != -1:
            os.close(descriptor)
        if temporary_identity is not None:
            _ = runtime_directory.unlink_file(temporary_name, expected_identity=temporary_identity)
        raise


def preflight_lease_admission(
    state: RuntimeState,
    *,
    lease_id: str,
    lease: LeaseRecord,
    fingerprint: str,
) -> int:
    """Reject a prospective lease before any runtime lifecycle side effect."""
    leases = state["leases"]
    if len(leases) >= _RUNTIME_STATE_MAX_LEASES:
        raise RuntimeError("Local MCP Brain runtime lease limit has been reached")
    sequence = state.get("lease_sequence")
    if not isinstance(sequence, int) or sequence < 0:
        sequence = max((lease_order(existing_id, record)[0] for existing_id, record in leases.items()), default=0)
    sequence += 1
    prospective_lease = {**lease, "acquired_order": sequence}
    prospective_state = {
        **state,
        "fingerprint": fingerprint if not leases else state["fingerprint"],
        "leases": {**leases, lease_id: prospective_lease},
        "lease_sequence": sequence,
    }
    if len(json.dumps(prospective_state, sort_keys=True).encode()) > _RUNTIME_STATE_MAX_BYTES:
        raise RuntimeError("Local MCP Brain runtime state exceeds its byte limit")
    return sequence


def prune_dead_leases(state: RuntimeState) -> bool:
    """Drop stale borrower records and report whether durable state changed."""
    changed = False
    leases = state["leases"]
    for lease_id, value in list(leases.items()):
        if process_identity(value["pid"]) != value["process_identity"]:
            del leases[lease_id]
            changed = True
    return changed


def lease_order(lease_id: str, lease: LeaseRecord) -> tuple[int, str]:
    order = lease.get("acquired_order")
    return (order if isinstance(order, int) and order >= 0 else 0, lease_id)


def elect_active_write_contract(state: RuntimeState) -> bool:
    """Retain the active write contract while incompatible borrowers remain."""
    leases = state["leases"]
    if not leases or any(not isinstance(lease.get("write_contract"), str) for lease in leases.values()):
        return False
    active_contract = state["fingerprint"]
    if any(lease.get("write_contract") == active_contract for lease in leases.values()):
        return False
    return False


def managed_process_is_current(state: RuntimeState) -> bool:
    return process_identity(state["pid"]) == state["process_identity"]
