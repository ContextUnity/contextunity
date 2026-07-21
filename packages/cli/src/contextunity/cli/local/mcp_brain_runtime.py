"""Cross-process lease coordination for the dedicated local MCP Brain."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self, TypedDict

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local.env import (
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
)
from pydantic import TypeAdapter, ValidationError

_RuntimeLock = _runtime_files.RuntimeLock
_ensure_secure_runtime_dir = _runtime_files.ensure_secure_runtime_dir
_open_secure_fd = _runtime_files.open_secure_fd
_require_supported_platform = _runtime_files.require_supported_platform

_STATE_SCHEMA = 1
_STARTUP_TIMEOUT_SECONDS = 20.0
_FINGERPRINT_ENV_KEYS = (
    "BRAIN_PORT",
    "CU_BRAIN_GRPC_URL",
    "CU_BRAIN_SQLITE_PATH",
    "CU_CONFIG_DIR",
    "CU_PLATFORM_SECRET",
)


class _LeaseRecord(TypedDict):
    pid: int
    process_identity: str


class _RuntimeState(TypedDict):
    schema: int
    endpoint: str
    fingerprint: str
    pid: int
    process_identity: str
    leases: dict[str, _LeaseRecord]


_RUNTIME_STATE_ADAPTER = TypeAdapter(_RuntimeState)


class _Process(Protocol):
    pid: int
    returncode: int | None

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def _endpoint_slug(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def runtime_state_path(endpoint: str, *, runtime_dir: Path) -> Path:
    """Return the manifest path for one dedicated MCP Brain endpoint."""
    return runtime_dir / f"mcp-brain-{_endpoint_slug(endpoint)}.json"


def _lock_path(endpoint: str, *, runtime_dir: Path) -> Path:
    return runtime_state_path(endpoint, runtime_dir=runtime_dir).with_suffix(".lock")


def _process_identity(pid: int) -> str | None:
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


def _source_signature(module_name: str) -> list[tuple[str, int, int]]:
    spec = find_spec(module_name)
    if spec is None:
        return []
    roots: list[Path] = []
    if spec.submodule_search_locations:
        roots.extend(Path(value) for value in spec.submodule_search_locations)
    elif spec.origin:
        roots.append(Path(spec.origin).parent)
    signature: list[tuple[str, int, int]] = []
    for root in roots:
        try:
            paths = sorted(root.rglob("*.py"))
        except OSError:
            continue
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            signature.append((str(path), stat.st_mtime_ns, stat.st_size))
    return signature


def _runtime_fingerprint() -> str:
    """Hash runtime inputs and imported source shape without storing secrets."""
    command, cwd = build_service_command("brain")
    environment = build_service_env()
    payload = {
        "schema": _STATE_SCHEMA,
        "python": str(Path(sys.executable).resolve()),
        "command": command,
        "cwd": cwd,
        "environment": {key: environment.get(key, "") for key in _FINGERPRINT_ENV_KEYS},
        "sources": {
            name: _source_signature(name)
            for name in ("contextunity.brain", "contextunity.core", "contextunity.cli.local")
        },
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _read_state(path: Path) -> _RuntimeState | None:
    try:
        descriptor = _open_secure_fd(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    try:
        with os.fdopen(descriptor, encoding="utf-8") as state_file:
            return _RUNTIME_STATE_ADAPTER.validate_json(state_file.read(), strict=True)
    except (OSError, ValidationError):
        return None


def _write_state(path: Path, state: _RuntimeState) -> None:
    _ensure_secure_runtime_dir(path.parent)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    descriptor = _open_secure_fd(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as state_file:
            _ = state_file.write(json.dumps(state, sort_keys=True))
        temporary.replace(path)
        path.chmod(0o600, follow_symlinks=False)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _start_brain(log_path: Path) -> _Process:
    command, cwd = build_service_command("brain")
    _ensure_secure_runtime_dir(log_path.parent)
    descriptor = _open_secure_fd(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    with os.fdopen(descriptor, "ab") as log:
        return subprocess.Popen(
            command,
            cwd=cwd,
            env=build_service_env(),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def _wait_until_reachable(endpoint: str, process: _Process) -> None:
    deadline = time.monotonic() + _STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        returncode = process.poll()
        if returncode is not None:
            raise RuntimeError(f"Local Brain exited during startup with code {returncode}")
        reachable, _detail = check_endpoint_reachable(endpoint)
        if reachable:
            return
        time.sleep(0.1)
    identity = _process_identity(process.pid)
    if identity is not None:
        _stop_managed_process(process.pid, identity)
    raise RuntimeError(f"Local Brain did not become reachable at {endpoint}")


def _stop_managed_process(pid: int, expected_identity: str) -> None:
    if _process_identity(pid) != expected_identity:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if _process_identity(pid) != expected_identity:
            return
        time.sleep(0.05)
    if _process_identity(pid) == expected_identity:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _stop_just_started_process(process: _Process) -> None:
    """Stop and reap the exact child through its owned process handle."""
    if process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=5.0)
    except ProcessLookupError:
        process.wait(timeout=5.0)
        return
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5.0)


def _prune_dead_leases(state: _RuntimeState) -> None:
    leases = state.get("leases")
    for lease_id, value in list(leases.items()):
        pid = value.get("pid")
        identity = value.get("process_identity")
        if _process_identity(pid) != identity:
            del leases[lease_id]


def _managed_process_is_current(state: _RuntimeState) -> bool:
    pid = state.get("pid")
    identity = state.get("process_identity")
    return _process_identity(pid) == identity


@dataclass(slots=True)
class BrainLease:
    """One borrower reference to a shared, managed local MCP Brain."""

    endpoint: str
    lease_id: str
    runtime_dir: Path
    started: bool
    _owned_process: _Process | None = None
    _released: bool = False

    def release(self) -> None:
        """Release this borrower and stop Brain only after the final live lease."""
        if self._released:
            return
        _require_supported_platform()
        _ensure_secure_runtime_dir(self.runtime_dir)
        state_path = runtime_state_path(self.endpoint, runtime_dir=self.runtime_dir)
        with _RuntimeLock(_lock_path(self.endpoint, runtime_dir=self.runtime_dir)):
            try:
                state = _read_state(state_path)
            except BaseException:
                if self._owned_process is not None:
                    _stop_just_started_process(self._owned_process)
                self._owned_process = None
                self._released = True
                raise
            if state is None:
                if self._owned_process is not None:
                    _stop_just_started_process(self._owned_process)
                self._owned_process = None
                self._released = True
                return
            _prune_dead_leases(state)
            leases = state["leases"]
            leases.pop(self.lease_id, None)
            if leases:
                _write_state(state_path, state)
            else:
                pid = state.get("pid")
                identity = state.get("process_identity")
                if self._owned_process is not None and self._owned_process.pid == pid:
                    _stop_just_started_process(self._owned_process)
                else:
                    _stop_managed_process(pid, identity)
                state_path.unlink(missing_ok=True)
        self._owned_process = None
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


def acquire_brain_lease(endpoint: str, *, runtime_dir: Path) -> BrainLease:
    """Acquire one cross-process lease, starting or replacing managed Brain safely."""
    _require_supported_platform()
    _ensure_secure_runtime_dir(runtime_dir)
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    fingerprint = _runtime_fingerprint()
    lease_id = uuid.uuid4().hex
    borrower_identity = _process_identity(os.getpid())
    if borrower_identity is None:
        raise RuntimeError("Cannot identify the local MCP borrower process")

    started = False
    started_process: _Process | None = None
    with _RuntimeLock(_lock_path(endpoint, runtime_dir=runtime_dir)):
        try:
            state = _read_state(state_path)
            reachable, _detail = check_endpoint_reachable(endpoint)
            if state is not None:
                _prune_dead_leases(state)
            managed = state is not None and _managed_process_is_current(state)

            if reachable and not managed:
                raise RuntimeError(
                    f"Reachable Brain at {endpoint} is not managed by the local MCP runtime; "
                    "stop it or configure a different forge.mcp_brain_port"
                )

            if managed and state is not None and state.get("fingerprint") != fingerprint:
                leases = state.get("leases", {})
                if leases:
                    raise RuntimeError("The managed local MCP Brain is incompatible but still has active borrowers")
                pid = state["pid"]
                identity = state["process_identity"]
                _stop_managed_process(pid, identity)
                reachable = False
                managed = False
                state_path.unlink(missing_ok=True)

            if managed and not reachable and state is not None and state["leases"]:
                raise RuntimeError(
                    "The managed local MCP Brain is temporarily unreachable while active borrowers remain"
                )

            if not reachable:
                if managed and state is not None:
                    _stop_managed_process(state["pid"], state["process_identity"])
                started_process = _start_brain(state_path.with_suffix(".log"))
                _wait_until_reachable(endpoint, started_process)
                started = True
                process_identity = _process_identity(started_process.pid)
                if process_identity is None:
                    raise RuntimeError("Cannot identify the started local MCP Brain process")
                state = _RuntimeState(
                    schema=_STATE_SCHEMA,
                    endpoint=endpoint,
                    fingerprint=fingerprint,
                    pid=started_process.pid,
                    process_identity=process_identity,
                    leases={},
                )

            if state is None:
                raise RuntimeError("Local MCP Brain runtime state is unavailable")
            leases = state["leases"]
            leases[lease_id] = {
                "pid": os.getpid(),
                "process_identity": borrower_identity,
            }
            _write_state(state_path, state)
        except BaseException:
            if started_process is not None:
                _stop_just_started_process(started_process)
                try:
                    state_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    return BrainLease(
        endpoint=endpoint,
        lease_id=lease_id,
        runtime_dir=runtime_dir,
        started=started,
        _owned_process=started_process,
    )


__all__ = ["BrainLease", "acquire_brain_lease", "runtime_state_path"]
