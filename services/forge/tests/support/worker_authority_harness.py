"""Real-process harnesses for Forge worker authority tests."""

from __future__ import annotations

import fcntl
import json
import os
import selectors
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypedDict

from contextunity.core.types import JsonDict, is_json_dict

from .worker_authority_brain_server import (
    document_ingest_lifecycle_server,
    unavailable_embedding_capability_server,
)

if TYPE_CHECKING:
    from contextunity.forge.workspace.identity import LocalWorkspace


@dataclass(frozen=True)
class WorkerLockObservation:
    """Lock state observed from a live worker without policy validation."""

    inode: int
    content: bytes
    mode: int
    owner: JsonDict | None


@dataclass(frozen=True)
class WorkerLockReleaseObservation:
    """Neutral snapshot of the canonical worker lock after termination."""

    state: Literal["present_released", "present_held", "missing"]


class _WorkerPopenKwargs(TypedDict, total=False):
    """Platform-dependent worker-launch options."""

    pass_fds: tuple[int, ...]


def worker_popen_kwargs(readiness_fd: int | None) -> _WorkerPopenKwargs:
    """Return only Popen options supported by the requested readiness lane."""
    if readiness_fd is None:
        return {}
    if os.name != "posix":
        raise RuntimeError("worker readiness file descriptors require POSIX")
    return {"pass_fds": (readiness_fd,)}


def wait_for_live_worker_lock(
    path: Path,
    process: subprocess.Popen[bytes],
    *,
    embedding_hold: Path | None = None,
) -> WorkerLockObservation:
    """Wait for a worker to hold its canonical lock and return its state."""
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            message = process.stderr.read() if process.stderr is not None else b""
            raise RuntimeError(f"worker exited before acquiring its lock: {message!r}")
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        except FileNotFoundError:
            time.sleep(0.05)
            continue
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                metadata = os.fstat(descriptor)
                content = os.read(descriptor, 512)
                owner = parse_worker_lock_owner(content)
                if embedding_hold is None or embedding_hold.exists():
                    return WorkerLockObservation(
                        inode=metadata.st_ino,
                        content=content,
                        mode=metadata.st_mode & 0o777,
                        owner=owner,
                    )
            else:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)
        time.sleep(0.05)
    raise TimeoutError("worker did not acquire its canonical lock")


def parse_worker_lock_owner(content: bytes) -> JsonDict | None:
    """Return a JSON-object lock owner when lock metadata is well-formed."""
    try:
        decoded: object = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return decoded if is_json_dict(decoded) else None


def wait_for_released_worker_lock(path: Path) -> WorkerLockReleaseObservation:
    """Observe whether the canonical lock is released without imposing policy."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError:
        return WorkerLockReleaseObservation(state="missing")
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return WorkerLockReleaseObservation(state="present_held")
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return WorkerLockReleaseObservation(state="present_released")
    finally:
        os.close(descriptor)


def read_worker_readiness(descriptor: int) -> JsonDict:
    """Read one bounded worker startup observation from the launcher pipe."""
    with selectors.DefaultSelector() as selector:
        selector.register(descriptor, selectors.EVENT_READ)
        if not selector.select(timeout=15):
            raise TimeoutError("worker did not report readiness")
    payload: object = json.loads(os.read(descriptor, 512))
    if not is_json_dict(payload):
        raise RuntimeError("worker readiness was not a JSON object")
    return payload


def read_embedding_observation(path: Path) -> JsonDict:
    """Read the real Brain capability-RPC observation."""
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    if not is_json_dict(payload):
        raise RuntimeError("embedding observation was not a JSON object")
    return payload


@contextmanager
def standalone_worker(
    cache_root: Path,
) -> Generator[tuple[LocalWorkspace, subprocess.Popen[bytes], str], None, None]:
    """Start a standalone Forge worker with a queued code-map job."""
    from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
    from contextunity.forge.workspace.identity import resolve_workspace_root

    workspace_root = Path.cwd()
    workspace = resolve_workspace_root(workspace_root, cache_root=cache_root)
    repository = ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")
    job = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="workspace.code_map.refresh.v1",
        resource_key=workspace.workspace_id,
        revision="authority-regression",
        payload={},
        policy=EnqueuePolicy(quiet_delay_seconds=30, max_delay_seconds=30),
    )
    env = {
        **os.environ,
        "MONOREPO_ROOT": str(workspace_root),
        "FORGE_WORKSPACE_ROOT": str(workspace_root),
        "FORGE_WORKSPACE_CACHE_ROOT": str(cache_root),
        "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
    }
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "contextunity.forge",
            "jobs",
            "worker",
            "--poll-seconds",
            "0.1",
        ],
        cwd=workspace_root,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        yield workspace, process, job["job_id"]
    finally:
        terminate_worker_process(process)


@contextmanager
def mcp_owned_worker(
    cache_root: Path,
    runtime_dir: Path,
    *,
    ignore_term: bool = False,
    block_embedding_capability: bool = False,
    readiness_fd: int | None = None,
    blocking_document_ingest: bool = False,
    controlled_document_ingest: bool = False,
    terminal_document_ingest_failure: bool = False,
    defer_start: bool = False,
) -> Generator[tuple[LocalWorkspace, subprocess.Popen[bytes], str, str, Path, Path], None, None]:
    """Start an MCP-owned worker with runtime state and a bearer token."""
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state
    from contextunity.cli.local.forge import mint_local_forge_docs_service_bearer

    from contextunity.forge.jobs.repository import EnqueuePolicy, ForgeJobRepository
    from contextunity.forge.mcp.write_contract import local_mcp_forge_worker_fingerprint
    from contextunity.forge.workspace.identity import resolve_workspace_root

    workspace_root = Path.cwd()
    workspace = resolve_workspace_root(workspace_root, cache_root=cache_root)
    repository = ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")
    if blocking_document_ingest or controlled_document_ingest:
        from contextunity.forge.documentation.jobs import enqueue_doc_refresh_job

        job = enqueue_doc_refresh_job(
            paths=["docs/testing/test-failure-recovery.md"],
            workspace=workspace,
        )
    else:
        job = repository.enqueue(
            workspace_id=workspace.workspace_id,
            kind="workspace.code_map.refresh.v1",
            resource_key=workspace.workspace_id,
            revision="mcp-authority-regression",
            payload={},
            policy=EnqueuePolicy(quiet_delay_seconds=30, max_delay_seconds=30),
        )
    start = runtime_dir / "start"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir.chmod(0o700)
    endpoint = "127.0.0.1:50151"
    state_path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=runtime_dir)
    worker_contract = local_mcp_forge_worker_fingerprint()
    write_contract = mcp_brain_contract.runtime_write_contract_fingerprint()
    env = {
        **os.environ,
        "MONOREPO_ROOT": str(workspace_root),
        "FORGE_WORKSPACE_ROOT": str(workspace_root),
        "FORGE_WORKSPACE_CACHE_ROOT": str(cache_root),
        "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
        "FORGE_DOCS_SERVICE_BEARER": mint_local_forge_docs_service_bearer(
            platform_secret="authority-test-secret"
        ),
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": str(state_path),
        "CU_FORGE_LOCAL_MCP_RUNTIME_DIR": str(runtime_dir),
        "CU_FORGE_LOCAL_MCP_EXPECTED_ENDPOINT": endpoint,
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "authority-lease",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
        "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT": worker_contract,
    }
    if ignore_term:
        env["CU_TEST_IGNORE_TERM"] = "1"
    if readiness_fd is not None:
        env["CU_FORGE_JOBS_READINESS_FD"] = str(readiness_fd)
    wrapper = (
        "import os, signal, sys, time\n"
        "from pathlib import Path\n"
        "while not Path(sys.argv[1]).exists(): time.sleep(0.01)\n"
        "if os.environ.get('CU_TEST_IGNORE_TERM') == '1': "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "os.execv(sys.executable, [sys.executable, '-m', "
        "'contextunity.cli.local.forge_jobs_worker'])\n"
    )
    brain_server: AbstractContextManager[tuple[str, Path, Path]]
    if controlled_document_ingest:
        brain_server = document_ingest_lifecycle_server(
            runtime_dir,
            terminal_failure=terminal_document_ingest_failure,
        )
    else:
        brain_server = unavailable_embedding_capability_server(
            runtime_dir,
            block_document_ingest=blocking_document_ingest,
            block_embedding_capability=block_embedding_capability,
        )
    with (
        brain_server as (
            brain_url,
            embedding_started,
            embedding_observation,
        )
    ):
        env["CU_BRAIN_GRPC_URL"] = brain_url
        popen_kwargs = worker_popen_kwargs(readiness_fd)
        process = subprocess.Popen(
            [sys.executable, "-c", wrapper, str(start)],
            cwd=workspace_root,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            start_new_session=True,
            **popen_kwargs,
        )
        try:
            profile: mcp_brain_contract.OperationalProfile = {
                "global_limit": 12,
                "heavy_limit": 2,
                "long_poll_limit": 4,
                "code_map_refresh_quiet_delay_ms": 300,
                "code_map_refresh_max_delay_ms": 2000,
                "jobs_idle_poll_ms": 100,
                "code_map_cache_reuse_enabled": False,
            }
            identity = process_identity(process.pid)
            state: mcp_brain_contract.RuntimeState = {
                "schema": mcp_brain_contract.STATE_SCHEMA,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": write_contract,
                "capacity": {
                    "global_limit": 12,
                    "heavy_limit": 2,
                    "long_poll_limit": 4,
                },
                "operational_profile": profile,
                "pid": process.pid,
                "process_identity": identity,
                "leases": {
                    "authority-lease": {
                        "pid": process.pid,
                        "process_identity": identity,
                        "client_name": "authority-test",
                        "write_contract": write_contract,
                        "worker_contract": worker_contract,
                        "acquired_order": 1,
                    }
                },
                "lease_sequence": 1,
            }
            mcp_brain_state.write_state(state_path, state)
            start.parent.mkdir(parents=True, exist_ok=True)
            if not defer_start:
                start.write_text("start", encoding="utf-8")
            yield (
                workspace,
                process,
                worker_contract,
                job["job_id"],
                embedding_started,
                embedding_observation,
            )
        finally:
            terminate_worker_process(process)


def process_identity(pid: int) -> str:
    """Return the Linux process identity used by the runtime lease."""
    stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    _head, separator, tail = stat.rpartition(")")
    fields = tail.split()
    if not separator or len(fields) <= 19:
        raise RuntimeError(f"could not determine process identity for PID {pid}")
    return f"{pid}:{fields[19]}"


def terminate_worker_process(process: subprocess.Popen[bytes]) -> None:
    """Terminate a worker process and close its captured stderr stream."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)
    if process.stderr is not None:
        process.stderr.close()
