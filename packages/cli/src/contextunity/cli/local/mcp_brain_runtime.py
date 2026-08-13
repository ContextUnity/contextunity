"""Cross-process lease coordination for the dedicated local MCP Brain."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from types import TracebackType
from typing import Literal, NotRequired, Protocol, Self, TypedDict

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

_STATE_SCHEMA = 2
_STARTUP_TIMEOUT_SECONDS = 20.0
_WRITE_CONTRACT_UNAVAILABLE = "unavailable"
_WRITE_CONTRACT_SOURCES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("contextunity.cli.config", ()),
    ("contextunity.cli.local.env", ()),
    ("contextunity.cli.local.doc_embeddings", ()),
    ("contextunity.cli.local.forge", ()),
    ("contextunity.cli.local.forge_jobs_worker", ()),
    ("contextunity.cli.local.mcp", ()),
    ("contextunity.cli.local.mcp_brain_runtime", ()),
    ("contextunity.cli.local.mcp_brain_runtime_files", ()),
    ("contextunity.cli.local.mcp_supervisor", ()),
    ("contextunity.cli.local.runtime_env", ()),
    ("contextunity.cli.local.supervisor", ()),
    ("contextunity.cli.local.write_contract_guard", ()),
    ("contextunity.forge.__main__", ()),
    ("contextunity.forge.config", ()),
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
            "repository_fencing.py",
            "repository_receipts.py",
            "repository_schema.py",
            "repository_storage.py",
            "repository_subscriptions.py",
            "runner.py",
            "runtime.py",
            "worker.py",
            "worker_lock.py",
        ),
    ),
    ("contextunity.forge.cli.jobs", ()),
    (
        "contextunity.forge.lab.mcp.tools",
        (
            "__init__.py",
            "cell_edges.py",
            "doc_job_tools.py",
            "docs.py",
            "ingestion.py",
            "workspace.py",
        ),
    ),
    (
        "contextunity.forge.mcp",
        (
            "__init__.py",
            "capacity.py",
            "errors.py",
            "server.py",
            "write_contract.py",
        ),
    ),
    (
        "contextunity.forge.workspace.code_map",
        (
            "__init__.py",
            "index_builder.py",
            "index_cache.py",
            "index_core.py",
            "index_extract.py",
            "index_model.py",
            "index_models.py",
            "index_python_links.py",
            "index_quality.py",
            "index_queries.py",
            "index_schema.py",
            "index_sources.py",
            "index_types.py",
            "refresh_job.py",
        ),
    ),
    ("contextunity.forge.workspace.ast_alias", ()),
    ("contextunity.forge.workspace.ast_patterns", ()),
    ("contextunity.forge.workspace.ast_search", ()),
    ("contextunity.forge.workspace.code_map_aliases", ()),
    ("contextunity.forge.workspace.code_map_analysis", ()),
    ("contextunity.forge.workspace.code_map_inspection", ()),
    ("contextunity.forge.workspace.code_map_operations", ()),
    ("contextunity.forge.workspace.code_map_overview", ()),
    ("contextunity.forge.workspace.code_map_query", ()),
    ("contextunity.forge.workspace.code_map_response", ()),
    ("contextunity.forge.workspace.code_map_service", ()),
    ("contextunity.forge.workspace.checkpoint_admission", ()),
    ("contextunity.forge.workspace.checkpoint_job_admission", ()),
    ("contextunity.forge.workspace.checkpoint_service", ()),
    ("contextunity.forge.workspace.checkpoint_support", ()),
    ("contextunity.forge.workspace.constants", ()),
    ("contextunity.forge.workspace.contracts", ()),
    ("contextunity.forge.workspace.exceptions", ()),
    ("contextunity.forge.workspace.identity", ()),
    ("contextunity.forge.workspace.jobs_api", ()),
    ("contextunity.forge.workspace.removal_proof", ()),
    ("contextunity.forge.workspace.runtime", ()),
    ("contextunity.forge.workspace.service", ()),
    ("contextunity.forge.workspace.source_snapshot", ()),
    # This is the complete composed SQLite write surface.  Do not collapse it
    # to ``store``: the store delegates durable mutations to these mixins.
    (
        "contextunity.brain.storage.sqlite",
        (
            "store.py",
            "schema.py",
            "_schema_braincell_hashes.py",
            "connection.py",
            "cell_edges.py",
            "_cell_edges_mutations.py",
            "_cell_edges_mutation_results.py",
            "_cell_edges_validation.py",
            "_cell_edges_projection.py",
            "cells.py",
            "conversation_history.py",
            "trace_artifacts.py",
            "traces.py",
            "udb.py",
            "blackboard.py",
            "synapses.py",
            "outcomes.py",
            "embedding_jobs.py",
            "source_lifecycle.py",
            "_source_lifecycle_ingest.py",
            "_source_lifecycle_graph_cells.py",
            "_source_lifecycle_delete.py",
            "_source_lifecycle_purge.py",
            "_source_lifecycle_purge_dependencies.py",
            "_source_lifecycle_common.py",
            "graph_enrichment.py",
        ),
    ),
    ("contextunity.brain.storage.user_facts_guard", ()),
    ("contextunity.brain.source_lifecycle", ("__init__.py",)),
    ("contextunity.brain.service.local", ()),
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


class _CapacityState(TypedDict):
    global_limit: int
    heavy_limit: int
    long_poll_limit: int


class _SchedulingState(TypedDict):
    code_map_refresh_quiet_delay_ms: int
    code_map_refresh_max_delay_ms: int
    jobs_idle_poll_ms: int
    code_map_cache_reuse_enabled: bool


class _RuntimeState(TypedDict):
    schema: int
    endpoint: str
    fingerprint: str
    capacity: _CapacityState
    pid: int
    process_identity: str
    leases: dict[str, _LeaseRecord]
    lease_sequence: NotRequired[int]


class _LegacyRuntimeState(TypedDict):
    schema: int
    endpoint: str
    fingerprint: str
    pid: int
    process_identity: str
    leases: dict[str, _LeaseRecord]
    lease_sequence: NotRequired[int]


_RUNTIME_STATE_ADAPTER = TypeAdapter(_RuntimeState)
_LEGACY_RUNTIME_STATE_ADAPTER = TypeAdapter(_LegacyRuntimeState)


class BrainRuntimeInspection(TypedDict):
    endpoint: str
    manifest_path: str
    validation: Literal["missing", "valid"]
    managed_identity: str | None
    borrower_identities: tuple[str, ...]
    linked_process_identities: tuple[str, ...]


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


def local_mcp_platform_secret(endpoint: str, *, runtime_dir: Path) -> str:
    """Return one generated mode-0600 signing secret scoped to this managed runtime."""
    _ensure_secure_runtime_dir(runtime_dir)
    path = runtime_dir / f"mcp-brain-{_endpoint_slug(endpoint)}.secret"
    with _RuntimeLock(path.with_suffix(".secret.lock")):
        try:
            descriptor = _open_secure_fd(path, os.O_RDONLY)
        except FileNotFoundError:
            secret = secrets.token_urlsafe(48)
            descriptor = _open_secure_fd(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            with os.fdopen(descriptor, "w", encoding="utf-8") as secret_file:
                _ = secret_file.write(secret)
            path.chmod(0o600, follow_symlinks=False)
            return secret
        with os.fdopen(descriptor, encoding="utf-8") as secret_file:
            secret = secret_file.read().strip()
        if len(secret) < 48:
            raise RuntimeError("Local MCP runtime signing secret is invalid")
        return secret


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
            "sqlite_path": str(Path(config.sqlite_path).expanduser().resolve()),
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
            "capacity": _runtime_capacity_state(),
            "scheduling": _runtime_scheduling_state(),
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


def _runtime_capacity_state() -> _CapacityState:
    """Return resolved non-secret limits that all borrowers must share."""
    from contextunity.cli.config import get_cli_config

    forge = get_cli_config().forge
    return {
        "global_limit": forge.mcp_capacity_global,
        "heavy_limit": forge.mcp_capacity_heavy,
        "long_poll_limit": forge.mcp_capacity_long_poll,
    }


def _runtime_scheduling_state() -> _SchedulingState:
    """Return resolved non-secret Forge scheduling values shared by all writers."""
    from contextunity.cli.config import get_cli_config

    forge = get_cli_config().forge
    return {
        "code_map_refresh_quiet_delay_ms": forge.code_map_refresh_quiet_delay_ms,
        "code_map_refresh_max_delay_ms": forge.code_map_refresh_max_delay_ms,
        "jobs_idle_poll_ms": forge.jobs_idle_poll_ms,
        "code_map_cache_reuse_enabled": forge.code_map_cache_reuse_enabled,
    }


def _read_state(
    path: Path,
    *,
    legacy_capacity: _CapacityState | None = None,
) -> _RuntimeState | None:
    try:
        descriptor = _open_secure_fd(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    try:
        with os.fdopen(descriptor, encoding="utf-8") as state_file:
            raw_state = state_file.read()
    except (OSError, ValidationError) as error:
        raise RuntimeError("Local MCP Brain runtime state is invalid") from error
    try:
        state = _RUNTIME_STATE_ADAPTER.validate_json(raw_state, strict=True)
    except ValidationError as error:
        if legacy_capacity is None:
            raise RuntimeError("Local MCP Brain runtime state is invalid") from error
        try:
            legacy = _LEGACY_RUNTIME_STATE_ADAPTER.validate_json(raw_state, strict=True)
        except ValidationError:
            raise RuntimeError("Local MCP Brain runtime state is invalid") from error
        if legacy["schema"] != 1:
            raise RuntimeError("Local MCP Brain runtime state schema is unsupported") from error
        state = _RUNTIME_STATE_ADAPTER.validate_python(
            {**legacy, "schema": _STATE_SCHEMA, "capacity": legacy_capacity}, strict=True
        )
    if state["schema"] != _STATE_SCHEMA:
        raise RuntimeError("Local MCP Brain runtime state schema is unsupported")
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


def inspect_brain_runtime(endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
    """Return a bounded non-secret process projection for reset admission."""
    path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    state = _read_state(path)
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
    proc_root = Path("/proc")
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            environment = (entry / "environ").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError as error:
            raise RuntimeError("Local MCP process inspection is incomplete") from error
        if any(value == b"CU_LOCAL_MCP_RUNTIME_STATE=" + marker for value in environment):
            identity = _process_identity(int(entry.name))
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


def _start_brain(log_path: Path, *, env_overrides: dict[str, str] | None = None) -> _Process:
    command, cwd = build_service_command("brain")
    _ensure_secure_runtime_dir(log_path.parent)
    descriptor = _open_secure_fd(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    with os.fdopen(descriptor, "ab") as log:
        environment_overrides = build_mcp_runtime_env_overrides()
        if env_overrides is not None:
            environment_overrides.update(env_overrides)
        environment = build_service_env(env_overrides=environment_overrides)
        return subprocess.Popen(
            command,
            cwd=cwd,
            env=environment,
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


def _elect_active_write_contract(state: _RuntimeState) -> bool:
    """Retain the active write contract while incompatible borrowers remain."""
    leases = state["leases"]
    if not leases or any(not isinstance(lease.get("write_contract"), str) for lease in leases.values()):
        return False
    active_contract = state["fingerprint"]
    if any(lease.get("write_contract") == active_contract for lease in leases.values()):
        return False
    # Borrowers with another fingerprint are read-only. Promoting one would
    # authorize writes under a contract that the running owner never accepted.
    return False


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
    _last_source_check: float = 0.0
    _source_current: bool = True

    def runtime_alive(self) -> bool:
        """Return whether this lease still names its unchanged managed runtime."""
        if self._released:
            return False
        now = time.monotonic()
        if now - self._last_source_check >= 5.0:
            self._source_current = _runtime_fingerprint() == self.write_contract
            self._last_source_check = now
        if not self._source_current:
            return False
        state_path = runtime_state_path(self.endpoint, runtime_dir=self.runtime_dir)
        try:
            with _RuntimeLock(_lock_path(self.endpoint, runtime_dir=self.runtime_dir)):
                state = _read_state(state_path)
                if state is None or self.lease_id not in state["leases"] or not _managed_process_is_current(state):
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
                _elect_active_write_contract(state)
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


def acquire_brain_lease(
    endpoint: str,
    *,
    runtime_dir: Path,
    brain_env_overrides: dict[str, str] | None = None,
) -> BrainLease:
    """Attach one borrower to the managed Brain; compatibility gates writes, not reads."""
    _require_supported_platform()
    _ensure_secure_runtime_dir(runtime_dir)
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    fingerprint = _runtime_fingerprint()
    capacity = _runtime_capacity_state()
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
            state = _read_state(state_path, legacy_capacity=capacity)
            reachable, _detail = check_endpoint_reachable(endpoint)
            if state is not None:
                state_changed = _prune_dead_leases(state)
                state_changed = _elect_active_write_contract(state) or state_changed
                if state_changed:
                    _write_state(state_path, state)
                if state["capacity"] != capacity:
                    raise RuntimeError("Local MCP runtime capacity conflicts with the active managed runtime")
                if state["leases"] and state["fingerprint"] != fingerprint:
                    raise RuntimeError("Local MCP write contract is incompatible with the active managed runtime")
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
                log_path = state_path.with_suffix(".log")
                started_process = (
                    _start_brain(log_path, env_overrides=brain_env_overrides)
                    if brain_env_overrides is not None
                    else _start_brain(log_path)
                )
                _wait_until_reachable(endpoint, started_process)
                started = True
                process_identity = _process_identity(started_process.pid)
                if process_identity is None:
                    raise RuntimeError("Cannot identify the started local MCP Brain process")
                state = _RuntimeState(
                    schema=_STATE_SCHEMA,
                    endpoint=endpoint,
                    fingerprint=fingerprint,
                    capacity=capacity,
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
