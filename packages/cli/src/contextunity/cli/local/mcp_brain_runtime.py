"""Cross-process lease coordination for the dedicated local MCP Brain."""

from __future__ import annotations

import os
import time
import uuid
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Self

from contextunity.cli.local import mcp_brain_contract as _contract
from contextunity.cli.local import mcp_brain_process as _process
from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local import mcp_brain_state as _state
from contextunity.cli.local.env import check_endpoint_reachable
from contextunity.cli.local.runtime_env import resolve_local_mcp_workspace_root

BrainRuntimeInspection = _contract.BrainRuntimeInspection
local_mcp_platform_secret = _state.local_mcp_platform_secret
runtime_operational_env = _state.runtime_operational_env
runtime_state_path = _state.runtime_state_path
runtime_write_contract_fingerprint = _contract.runtime_write_contract_fingerprint
inspect_brain_runtime = _state.inspect_brain_runtime


def _stop_owned_process(process: _contract.Process, expected_identity: str | None) -> None:
    """Refuse to signal an owned process group without its spawn identity."""
    if expected_identity is None:
        raise RuntimeError("Local MCP Brain owned process identity is unavailable")
    _process.stop_just_started_process(process, expected_identity=expected_identity)


def _stop_just_started_process(
    process: _contract.Process | None,
    process_identity: str | None,
) -> None:
    """Reap only a process that this acquisition started."""
    if process is None or process_identity is None:
        return
    _stop_owned_process(process, process_identity)


def _rollback_published_state(
    runtime_directory: _runtime_files.RuntimeDirectory,
    state_name: str,
    published_state_identity: tuple[int, int] | None,
) -> None:
    """Remove only a state manifest still owned by the failed acquisition."""
    if published_state_identity is None:
        return
    try:
        if runtime_directory.unlink_file(state_name, expected_identity=published_state_identity):
            runtime_directory.fsync()
    except OSError:
        pass


def _restore_pre_acquisition_state(
    state_path: Path,
    state: _contract.RuntimeState,
    runtime_directory: _runtime_files.RuntimeDirectory,
    published_state_identity: tuple[int, int],
) -> None:
    """Restore and sync an existing runtime manifest only while its failed join remains current."""
    _state.write_state(
        state_path,
        state,
        runtime_directory=runtime_directory,
        expected_current_identity=published_state_identity,
    )


@dataclass(slots=True)
class BrainLease:
    """One borrower reference to a shared, managed local MCP Brain."""

    endpoint: str
    lease_id: str
    runtime_dir: Path
    started: bool
    write_contract: str = _contract.WRITE_CONTRACT_UNAVAILABLE
    worker_contract: str = _contract.WRITE_CONTRACT_UNAVAILABLE
    write_enabled: bool = False
    _owned_process: _contract.Process | None = None
    _owned_process_identity: str | None = None
    _released: bool = False
    _last_source_check: float = 0.0
    _source_current: bool = True

    def runtime_alive(self) -> bool:
        """Return whether this lease still names its unchanged managed runtime."""
        if self._released:
            return False
        now = time.monotonic()
        if now - self._last_source_check >= 5.0:
            self._source_current = _contract.runtime_fingerprint() == self.write_contract
            self._last_source_check = now
        if not self._source_current:
            return False
        state_path = _state.runtime_state_path(self.endpoint, runtime_dir=self.runtime_dir)
        try:
            with _runtime_files.RuntimeDirectory.open(self.runtime_dir) as runtime_directory:
                with _runtime_files.RuntimeLock(
                    _state.lock_path(self.endpoint, runtime_dir=self.runtime_dir),
                    runtime_directory=runtime_directory,
                ):
                    state = _state.read_state(state_path, runtime_directory=runtime_directory)
                    if (
                        state is None
                        or self.lease_id not in state["leases"]
                        or not _state.managed_process_is_current(state)
                    ):
                        return False
            reachable, _detail = check_endpoint_reachable(self.endpoint)
            return reachable
        except BaseException:
            return False

    def release(self) -> None:
        """Release this borrower and stop Brain only after the final live lease."""
        if self._released:
            return
        _runtime_files.require_supported_platform()
        state_path = _state.runtime_state_path(self.endpoint, runtime_dir=self.runtime_dir)
        with _runtime_files.RuntimeDirectory.open(self.runtime_dir) as runtime_directory:
            with _runtime_files.RuntimeLock(
                _state.lock_path(self.endpoint, runtime_dir=self.runtime_dir),
                runtime_directory=runtime_directory,
            ):
                try:
                    state = _state.read_state(state_path, runtime_directory=runtime_directory)
                except BaseException:
                    if self._owned_process is not None:
                        _stop_owned_process(self._owned_process, self._owned_process_identity)
                    self._owned_process = None
                    self._owned_process_identity = None
                    self._released = True
                    raise
                if state is None:
                    if self._owned_process is not None:
                        _stop_owned_process(self._owned_process, self._owned_process_identity)
                    self._owned_process = None
                    self._owned_process_identity = None
                    self._released = True
                    return
                state_identity = runtime_directory.file_identity(state_path.name)
                _state.prune_dead_leases(state)
                leases = state["leases"]
                leases.pop(self.lease_id, None)
                if leases:
                    _state.elect_active_write_contract(state)
                    _state.write_state(state_path, state, runtime_directory=runtime_directory)
                else:
                    pid = state["pid"]
                    identity = state["process_identity"]
                    if self._owned_process is not None:
                        if self._owned_process_identity != identity:
                            raise RuntimeError("Local MCP Brain owned process identity does not match runtime state")
                        _stop_owned_process(self._owned_process, self._owned_process_identity)
                    if self._owned_process is None or self._owned_process.pid != pid:
                        _process.stop_managed_process(pid, identity)
                    if runtime_directory.unlink_file(state_path.name, expected_identity=state_identity):
                        runtime_directory.fsync()
        self._owned_process = None
        self._owned_process_identity = None
        self._released = True

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        _ = (exc_type, exc_value, traceback)
        self.release()


def acquire_brain_lease(
    endpoint: str,
    *,
    runtime_dir: Path,
    workspace_root: Path | None = None,
    brain_env_overrides: dict[str, str] | None = None,
) -> BrainLease:
    """Attach one write-capable borrower to the compatible managed Brain runtime."""
    if workspace_root is None:
        workspace_root = resolve_local_mcp_workspace_root()
    _runtime_files.require_supported_platform()
    fingerprint = _contract.runtime_fingerprint()
    if fingerprint == _contract.WRITE_CONTRACT_UNAVAILABLE:
        raise RuntimeError("Local MCP persisted document contract is unavailable")
    worker_contract = _contract.local_mcp_forge_worker_fingerprint()
    if worker_contract == _contract.WRITE_CONTRACT_UNAVAILABLE:
        raise RuntimeError("Local MCP Forge worker contract is unavailable")
    _process.validate_brain_env_overrides(brain_env_overrides)
    state_path = _state.runtime_state_path(endpoint, runtime_dir=runtime_dir)
    capacity = _state.runtime_capacity_state()
    operational_profile = _state.runtime_operational_profile()
    lease_id = uuid.uuid4().hex
    borrower_pid = os.getpid()
    borrower_identity = _state.process_identity(borrower_pid)
    if borrower_identity is None:
        raise RuntimeError("Cannot identify the local MCP borrower process")
    lease_record: _contract.LeaseRecord = {
        "pid": borrower_pid,
        "process_identity": borrower_identity,
        "client_name": _state.process_name(borrower_pid),
        "write_contract": fingerprint,
        "worker_contract": worker_contract,
        "acquired_order": 0,
    }

    started = False
    write_enabled = False
    started_process: _contract.Process | None = None
    started_process_identity: str | None = None
    published_state_identity: tuple[int, int] | None = None
    pre_acquisition_state: _contract.RuntimeState | None = None
    with _runtime_files.RuntimeDirectory.open(runtime_dir) as runtime_directory:
        with _runtime_files.RuntimeLock(
            _state.lock_path(endpoint, runtime_dir=runtime_dir),
            runtime_directory=runtime_directory,
        ):
            try:
                state = _state.read_state(state_path, legacy_capacity=capacity, runtime_directory=runtime_directory)
                if state is not None and state["endpoint"] != endpoint:
                    raise RuntimeError("Local MCP Brain runtime endpoint is ambiguous")
                reachable, _detail = check_endpoint_reachable(endpoint)
                if state is not None:
                    pre_acquisition_state = deepcopy(state)
                    managed = _state.managed_process_is_current(state)
                    _ = _state.prune_dead_leases(state)
                    _ = _state.elect_active_write_contract(state)
                    if state["fingerprint"] != fingerprint:
                        if state["fingerprint"] == _contract.WRITE_CONTRACT_UNAVAILABLE or state["leases"]:
                            raise RuntimeError(
                                "Local MCP write contract is incompatible with the active managed runtime"
                            )
                        if managed and reachable:
                            _process.stop_managed_process(state["pid"], state["process_identity"])
                            managed = False
                            reachable = False
                    sequence = _state.preflight_lease_admission(
                        state, lease_id=lease_id, lease=lease_record, fingerprint=fingerprint
                    )
                else:
                    managed = False
                    sequence = _state.preflight_lease_admission(
                        _contract.RuntimeState(
                            schema=_contract.STATE_SCHEMA,
                            endpoint=endpoint,
                            fingerprint=fingerprint,
                            capacity=capacity,
                            pid=9_999_999_999,
                            process_identity="0" * 64,
                            leases={},
                            lease_sequence=0,
                            operational_profile=operational_profile,
                        ),
                        lease_id=lease_id,
                        lease=lease_record,
                        fingerprint=fingerprint,
                    )
                if reachable and not managed:
                    raise RuntimeError(
                        f"Reachable Brain at {endpoint} is not managed by the local MCP runtime; "
                        "stop it or configure a different forge.mcp_brain_port"
                    )
                if managed and not reachable and state is not None and state["leases"]:
                    raise RuntimeError(
                        "The managed local MCP Brain is temporarily unreachable while active borrowers remain"
                    )
                if not reachable:
                    if managed and state is not None:
                        _process.stop_managed_process(state["pid"], state["process_identity"])
                    log_path = state_path.with_suffix(".log")
                    started_process = _process.start_brain(
                        log_path, workspace_root=workspace_root, env_overrides=brain_env_overrides
                    )
                    started_process_identity = _state.process_identity(started_process.pid)
                    if started_process_identity is None:
                        raise RuntimeError("Cannot identify the started local MCP Brain process")
                    _process.wait_until_reachable(
                        endpoint,
                        started_process,
                        expected_identity=started_process_identity,
                        log_path=log_path,
                    )
                    started = True
                    state = _contract.RuntimeState(
                        schema=_contract.STATE_SCHEMA,
                        endpoint=endpoint,
                        fingerprint=fingerprint,
                        capacity=capacity,
                        pid=started_process.pid,
                        process_identity=started_process_identity,
                        leases={},
                        lease_sequence=0,
                        operational_profile=operational_profile,
                    )
                if state is None:
                    raise RuntimeError("Local MCP Brain runtime state is unavailable")
                leases = state["leases"]
                if not leases:
                    state["fingerprint"] = fingerprint
                state["lease_sequence"] = sequence
                lease_record["acquired_order"] = sequence
                leases[lease_id] = lease_record
                write_enabled = (
                    fingerprint != _contract.WRITE_CONTRACT_UNAVAILABLE and state["fingerprint"] == fingerprint
                )
                _state.write_state(state_path, state, runtime_directory=runtime_directory)
                published_state_identity = runtime_directory.file_identity(state_path.name)
            except _state.PublishedStateSyncError as error:
                if started_process is None and pre_acquisition_state is not None:
                    _restore_pre_acquisition_state(
                        state_path,
                        pre_acquisition_state,
                        runtime_directory,
                        error.identity,
                    )
                _stop_just_started_process(started_process, started_process_identity)
                _rollback_published_state(runtime_directory, state_path.name, error.identity)
                raise
            except BaseException:
                _stop_just_started_process(started_process, started_process_identity)
                _rollback_published_state(runtime_directory, state_path.name, published_state_identity)
                raise

    return BrainLease(
        endpoint=endpoint,
        lease_id=lease_id,
        runtime_dir=runtime_dir,
        started=started,
        write_contract=fingerprint,
        worker_contract=worker_contract,
        write_enabled=write_enabled,
        _owned_process=started_process,
        _owned_process_identity=started_process_identity,
    )


__all__ = [
    "BrainLease",
    "acquire_brain_lease",
    "runtime_state_path",
    "runtime_write_contract_fingerprint",
]
