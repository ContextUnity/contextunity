"""Cross-process lease coordination for the dedicated local MCP Brain."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from types import TracebackType
from typing import NotRequired, Protocol, Self, TypedDict

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local.env import (
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
)
from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides
from pydantic import TypeAdapter, ValidationError

_RuntimeLock = _runtime_files.RuntimeLock
_ensure_secure_runtime_dir = _runtime_files.ensure_secure_runtime_dir
_open_secure_fd = _runtime_files.open_secure_fd
_require_supported_platform = _runtime_files.require_supported_platform

_STATE_SCHEMA = 1
_STARTUP_TIMEOUT_SECONDS = 20.0
_WRITE_CONTRACT_UNAVAILABLE = "unavailable"
_WRITE_CONTRACT_SOURCES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("contextunity.cli.local.doc_embeddings", ()),
    ("contextunity.cli.local.forge", ()),
    ("contextunity.cli.local.forge_jobs_worker", ()),
    ("contextunity.cli.local.mcp", ()),
    ("contextunity.cli.local.mcp_brain_runtime", ()),
    ("contextunity.cli.local.mcp_supervisor", ()),
    ("contextunity.cli.local.supervisor", ()),
    ("contextunity.cli.local.write_contract_guard", ()),
    (
        "contextunity.forge.documentation",
        (
            "__init__.py",
            "contracts.py",
            "jobs.py",
            "models.py",
            "normalization.py",
            "refresh.py",
            "service.py",
            "sources.py",
        ),
    ),
    (
        "contextunity.forge.jobs",
        (
            "__init__.py",
            "contracts.py",
            "errors.py",
            "registry.py",
            "repository.py",
            "repository_admission.py",
            "repository_claims.py",
            "repository_contract.py",
            "repository_storage.py",
            "repository_subscriptions.py",
            "runner.py",
            "runtime.py",
            "worker.py",
            "worker_lock.py",
        ),
    ),
    ("contextunity.forge.lab.mcp.tools.doc_job_tools", ()),
    ("contextunity.forge.lab.mcp.tools.workspace", ()),
    ("contextunity.forge.mcp.write_contract", ()),
    (
        "contextunity.forge.workspace.code_map",
        (
            "__init__.py",
            "index_builder.py",
            "index_core.py",
            "index_extract.py",
            "index_model.py",
            "index_python_links.py",
            "index_quality.py",
            "index_queries.py",
            "index_sources.py",
            "index_types.py",
            "refresh_job.py",
        ),
    ),
    ("contextunity.forge.workspace.code_map_query", ()),
    ("contextunity.forge.workspace.code_map_operations", ()),
    ("contextunity.forge.workspace.code_map_service", ()),
    ("contextunity.forge.workspace.checkpoint_admission", ()),
    ("contextunity.forge.workspace.checkpoint_service", ()),
    ("contextunity.forge.workspace.service", ()),
    ("contextunity.worker.jobs.embedding_enrichment_runtime", ()),
    ("contextunity.brain.core.config.providers", ()),
    (
        "contextunity.brain.service.embeddings",
        (
            "__init__.py",
            "cache.py",
            "contracts.py",
            "deterministic.py",
            "factory.py",
            "http.py",
            "onnx.py",
            "sentence_transformers.py",
        ),
    ),
)
_WRITE_CONTRACT_MODULES = tuple(module_name for module_name, _paths in _WRITE_CONTRACT_SOURCES)


class _LeaseRecord(TypedDict):
    pid: int
    process_identity: str
    write_contract: NotRequired[str]
    client_name: NotRequired[str]
    acquired_order: NotRequired[int]


class _RuntimeState(TypedDict):
    schema: int
    endpoint: str
    fingerprint: str
    pid: int
    process_identity: str
    leases: dict[str, _LeaseRecord]
    lease_sequence: NotRequired[int]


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


def _process_name(pid: int) -> str:
    """Return a bounded non-secret process label for an active lease holder."""
    try:
        value = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"
    normalized = "".join(character for character in value if character.isprintable()).strip()
    return normalized[:64] or "unknown"


def _source_signature(
    module_name: str,
    relative_paths: tuple[str, ...],
) -> list[tuple[str, str, str]]:
    """Hash one explicitly inventoried module or exact package file set."""
    spec = find_spec(module_name)
    if spec is None:
        raise FileNotFoundError(f"Write-contract module is unavailable: {module_name}")
    signature: list[tuple[str, str, str]] = []
    if relative_paths:
        roots = tuple(spec.submodule_search_locations or ())
        if len(roots) != 1:
            raise FileNotFoundError(f"Write-contract package root is ambiguous: {module_name}")
        root = Path(roots[0])
        for relative_path in relative_paths:
            path = root / relative_path
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            signature.append((module_name, relative_path, digest))
    elif spec.origin and not spec.submodule_search_locations:
        path = Path(spec.origin)
        signature.append((module_name, path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
    if not signature:
        raise FileNotFoundError(f"Write-contract source is unavailable: {module_name}")
    return signature


def _embedding_profile() -> dict[str, object] | None:
    """Return the resolved non-secret embedding profile that controls vector writes."""
    try:
        from contextunity.brain.core.config.main import load_config

        config = load_config()
        return {
            "embeddings": config.embeddings.model_dump(mode="json", exclude={"api_key"}),
            "postgres_vector_dim": config.postgres.vector_dim,
        }
    except Exception:
        return None


def _runtime_fingerprint() -> str:
    """Hash only controlled documentation/Code Map write inputs, never all source."""
    embedding_profile = _embedding_profile()
    if embedding_profile is None:
        return _WRITE_CONTRACT_UNAVAILABLE
    try:
        payload = {
            "contract": "local-mcp-write/v1",
            "embedding_profile": embedding_profile,
            "sources": {
                module_name: _source_signature(module_name, relative_paths)
                for module_name, relative_paths in _WRITE_CONTRACT_SOURCES
            },
        }
    except Exception:
        return _WRITE_CONTRACT_UNAVAILABLE
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def runtime_write_contract_fingerprint() -> str:
    """Return the current local write-contract fingerprint for supervised workers."""
    return _runtime_fingerprint()


def _read_state(path: Path) -> _RuntimeState | None:
    try:
        descriptor = _open_secure_fd(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    try:
        with os.fdopen(descriptor, encoding="utf-8") as state_file:
            state = _RUNTIME_STATE_ADAPTER.validate_json(state_file.read(), strict=True)
    except (OSError, ValidationError):
        return None
    if state["schema"] != _STATE_SCHEMA:
        return None
    sequence = state.get("lease_sequence")
    incomplete_lease_state = (
        not isinstance(sequence, int)
        or sequence < 0
        or any(
            not isinstance(lease.get("write_contract"), str)
            or not isinstance(lease.get("client_name"), str)
            or not isinstance(lease.get("acquired_order"), int)
            or int(lease.get("acquired_order", 0)) < 1
            for lease in state["leases"].values()
        )
    )
    if incomplete_lease_state:
        state["fingerprint"] = _WRITE_CONTRACT_UNAVAILABLE
        for order, (_lease_id, lease) in enumerate(state["leases"].items(), start=1):
            lease["write_contract"] = _WRITE_CONTRACT_UNAVAILABLE
            lease["client_name"] = _process_name(lease["pid"])
            lease["acquired_order"] = order
        state["lease_sequence"] = len(state["leases"])
        return state
    return state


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
            env=build_service_env(env_overrides=build_mcp_runtime_env_overrides()),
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


def _prune_dead_leases(state: _RuntimeState) -> bool:
    """Drop stale borrower records and report whether durable state changed."""
    changed = False
    leases = state["leases"]
    for lease_id, value in list(leases.items()):
        if _process_identity(value["pid"]) != value["process_identity"]:
            del leases[lease_id]
            changed = True
    return changed


def _lease_order(lease_id: str, lease: _LeaseRecord) -> tuple[int, str]:
    order = lease.get("acquired_order")
    return (order if isinstance(order, int) and order >= 0 else 0, lease_id)


def _managed_process_is_current(state: _RuntimeState) -> bool:
    return _process_identity(state["pid"]) == state["process_identity"]


@dataclass(slots=True)
class BrainLease:
    """One borrower reference to a shared, managed local MCP Brain."""

    endpoint: str
    lease_id: str
    runtime_dir: Path
    started: bool
    write_contract: str = _WRITE_CONTRACT_UNAVAILABLE
    write_enabled: bool = False
    _owned_process: _Process | None = None
    _released: bool = False

    def runtime_alive(self) -> bool:
        """Return whether this lease still names a reachable managed Brain."""
        if self._released:
            return False
        state_path = runtime_state_path(self.endpoint, runtime_dir=self.runtime_dir)
        try:
            with _RuntimeLock(_lock_path(self.endpoint, runtime_dir=self.runtime_dir)):
                state = _read_state(state_path)
                if (
                    state is None
                    or self.lease_id not in state["leases"]
                    or not _managed_process_is_current(state)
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
                pid = state["pid"]
                identity = state["process_identity"]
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
    """Attach one borrower to the managed Brain; compatibility gates writes, not reads."""
    _require_supported_platform()
    _ensure_secure_runtime_dir(runtime_dir)
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    fingerprint = _runtime_fingerprint()
    lease_id = uuid.uuid4().hex
    borrower_pid = os.getpid()
    borrower_identity = _process_identity(borrower_pid)
    if borrower_identity is None:
        raise RuntimeError("Cannot identify the local MCP borrower process")

    started = False
    write_enabled = False
    started_process: _Process | None = None
    with _RuntimeLock(_lock_path(endpoint, runtime_dir=runtime_dir)):
        try:
            state = _read_state(state_path)
            reachable, _detail = check_endpoint_reachable(endpoint)
            if state is not None:
                state_changed = _prune_dead_leases(state)
                if state_changed:
                    _write_state(state_path, state)
            managed = state is not None and _managed_process_is_current(state)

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
                    lease_sequence=0,
                )

            if state is None:
                raise RuntimeError("Local MCP Brain runtime state is unavailable")
            leases = state["leases"]
            if not leases:
                state["fingerprint"] = fingerprint
            sequence = state.get("lease_sequence")
            if not isinstance(sequence, int) or sequence < 0:
                sequence = max(
                    (_lease_order(existing_id, lease)[0] for existing_id, lease in leases.items()), default=0
                )
            sequence += 1
            state["lease_sequence"] = sequence
            leases[lease_id] = {
                "pid": borrower_pid,
                "process_identity": borrower_identity,
                "client_name": _process_name(borrower_pid),
                "write_contract": fingerprint,
                "acquired_order": sequence,
            }
            write_enabled = fingerprint != _WRITE_CONTRACT_UNAVAILABLE and state["fingerprint"] == fingerprint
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
        write_contract=fingerprint,
        write_enabled=write_enabled,
        _owned_process=started_process,
    )


__all__ = [
    "BrainLease",
    "acquire_brain_lease",
    "runtime_state_path",
    "runtime_write_contract_fingerprint",
]
