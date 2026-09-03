"""STDIO Forge MCP launcher with a cross-process leased local Brain."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from types import FrameType
from typing import Generator, NoReturn

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local.forge import (
    FORGE_JOBS_WORKER_COMMAND,
    ForgeJobsReadiness,
    build_forge_subprocess_env,
    build_stdio_mcp_read_env,
    credential_restart_delay,
    mint_local_forge_docs_read_bearer,
    mint_local_forge_docs_service_bearer,
    read_forge_jobs_worker_readiness,
)
from contextunity.cli.local.mcp_child_lifecycle import LOCAL_MCP_LAUNCHER_PID_ENV
from contextunity.cli.local.mcp_process_diagnostics import child_startup_diagnostic
from contextunity.cli.local.supervisor_process import terminate_process


class _TerminationRequested(BaseException):
    """Translate an OS termination signal into normal launcher unwinding."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


class _MandatoryWriterExited(RuntimeError):
    """Identify a jobs worker that exited while Forge MCP was still running."""


def _credential_restart_delay(bearer: str) -> float:
    """Compatibility wrapper for the canonical Forge credential timer."""
    return credential_restart_delay(bearer)


def _request_termination(signum: int, _frame: FrameType | None) -> NoReturn:
    raise _TerminationRequested(signum)


class _TerminationSignalState:
    """Keep termination handling installed without interrupting teardown."""

    def __init__(self) -> None:
        self.signum: int | None = None
        self.tearing_down = False

    def request(self, signum: int, frame: FrameType | None) -> None:
        self.signum = signum
        if not self.tearing_down:
            _request_termination(signum, frame)


def _start_docs_worker(
    env: dict[str, str],
    *,
    workspace_root: Path,
) -> tuple[subprocess.Popen[bytes], ForgeJobsReadiness]:
    """Start the stdio launcher's independently owned queue consumer."""
    read_fd, write_fd = os.pipe()
    worker_env = dict(env)
    worker_env["CU_FORGE_JOBS_READINESS_FD"] = str(write_fd)
    try:
        proc = subprocess.Popen(
            list(FORGE_JOBS_WORKER_COMMAND),
            cwd=str(workspace_root),
            env=worker_env,
            stdout=sys.stderr,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            pass_fds=(write_fd,),
        )
    except BaseException:
        os.close(read_fd)
        raise
    finally:
        os.close(write_fd)
    try:
        readiness = read_forge_jobs_worker_readiness(read_fd, proc)
    except BaseException:
        _terminate_docs_worker(proc)
        raise
    finally:
        os.close(read_fd)
    return proc, readiness


def _terminate_owned_process(proc: subprocess.Popen[bytes], *, owner: str) -> None:
    """Boundedly terminate and reap one owned process group."""
    # FastMCP reserves stdout for JSON-RPC frames, including during teardown.
    with redirect_stdout(sys.stderr):
        terminate_process(f"Local MCP {owner}", proc)


def _terminate_docs_worker(proc: subprocess.Popen[bytes]) -> None:
    """Boundedly terminate and reap the owned worker process group."""
    _terminate_owned_process(proc, owner="docs worker")


def _run_forge_with_supervision(
    command: list[str],
    *,
    cwd: str | None,
    env: dict[str, str],
    docs_worker: subprocess.Popen[bytes] | None,
    runtime_alive: Callable[[], bool],
    embedding_thread: object | None = None,
    pass_fds: tuple[int, ...] = (),
    stderr_log: Path,
) -> int:
    """Run Forge while supervising children and the acquired source contract."""
    _ = embedding_thread  # Embeddings are owned by the jobs worker, not this launcher.
    _runtime_files.ensure_secure_runtime_dir(stderr_log.parent)
    descriptor = _runtime_files.open_secure_fd(stderr_log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    with os.fdopen(descriptor, "ab") as log:
        forge = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stderr=log,
            start_new_session=True,
            pass_fds=pass_fds,
        )
    next_runtime_check = 0.0
    try:
        while True:
            forge_status = forge.poll()
            if forge_status is not None:
                _terminate_owned_process(forge, owner="Forge MCP")
                if forge_status != 0:
                    detail = child_startup_diagnostic(stderr_log)
                    raise RuntimeError(f"Local Forge MCP exited with code {forge_status}; diagnostic: {detail}")
                return forge_status
            if docs_worker is not None:
                worker_status = docs_worker.poll()
                if worker_status is not None:
                    raise _MandatoryWriterExited(
                        f"Local MCP docs worker exited unexpectedly with status {worker_status}"
                    )
            now = time.monotonic()
            if now >= next_runtime_check:
                if not runtime_alive():
                    raise RuntimeError("Local MCP managed runtime exited or its source contract changed")
                next_runtime_check = now + 0.5
            time.sleep(0.05)
    except BaseException as failure:
        try:
            _terminate_owned_process(forge, owner="Forge MCP")
        except BaseException as cleanup_error:
            raise BaseExceptionGroup(
                "Local MCP Forge failure and termination failed",
                [failure, cleanup_error],
            ) from None
        raise


@contextmanager
def _termination_signals_as_exceptions() -> Generator[_TerminationSignalState]:
    """Ensure TERM/INT execute lease cleanup before the launcher exits."""
    state = _TerminationSignalState()
    previous_handlers = {signum: signal.signal(signum, state.request) for signum in (signal.SIGTERM, signal.SIGINT)}
    try:
        yield state
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_local_mcp_stdio() -> int:
    """Run Forge MCP over stdio, reusing Brain or owning one temporary Brain process."""
    from contextunity.cli.local.runtime_env import mcp_runtime_environment

    with mcp_runtime_environment() as workspace_root:
        return _run_local_mcp_stdio(workspace_root=workspace_root)


def _run_local_mcp_stdio(*, workspace_root: Path) -> int:
    """Run the MCP subprocesses with resolved environment already applied."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.runtime_env import local_mcp_brain_url
    from contextunity.worker.config import reset_config as reset_worker_config

    reset_worker_config()
    config = get_cli_config()
    brain_url = local_mcp_brain_url()
    from contextunity.cli.local.mcp_brain_runtime import (
        acquire_brain_lease,
        local_mcp_platform_secret,
        runtime_operational_env,
        runtime_state_path,
    )
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_DIR_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WORKER_CONTRACT_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
        LocalMcpWriteContractContext,
    )

    brain_lease = None
    credential_timer: threading.Timer | None = None
    docs_worker = None
    result: int | None = None
    failure: BaseException | None = None
    write_contract_context: LocalMcpWriteContractContext | None = None
    with _termination_signals_as_exceptions() as termination:
        try:
            runtime_env = build_stdio_mcp_read_env(
                build_forge_subprocess_env(
                    mode="subprocess",
                    include_operator_credentials=False,
                    workspace_root=workspace_root,
                )
            )
            runtime_secret = local_mcp_platform_secret(
                brain_url,
                runtime_dir=config.forge.mcp_brain_runtime_dir,
            )
            docs_read_bearer = mint_local_forge_docs_read_bearer(platform_secret=runtime_secret)
            credential_timer = threading.Timer(
                _credential_restart_delay(docs_read_bearer),
                lambda: os.kill(os.getpid(), signal.SIGTERM),
            )
            credential_timer.daemon = True
            credential_timer.start()
            brain_lease = acquire_brain_lease(
                brain_url,
                runtime_dir=config.forge.mcp_brain_runtime_dir,
                workspace_root=workspace_root,
                brain_env_overrides={
                    "CU_PLATFORM_SECRET": runtime_secret,
                    "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": str(config.forge.mcp_brain_read_deadline_ms),
                },
            )
            lease_id = getattr(brain_lease, "lease_id", None)
            if isinstance(lease_id, str) and lease_id:
                write_contract_context = LocalMcpWriteContractContext(
                    runtime_state_path=runtime_state_path(
                        brain_url,
                        runtime_dir=config.forge.mcp_brain_runtime_dir,
                    ),
                    runtime_dir=config.forge.mcp_brain_runtime_dir,
                    lease_id=lease_id,
                    expected_endpoint=brain_url,
                )
            if write_contract_context is None:
                raise RuntimeError("Local MCP Brain lease context is unavailable")
            write_enabled = bool(getattr(brain_lease, "write_enabled", False))
            if not write_enabled:
                raise RuntimeError("Local MCP write contract is incompatible with the active managed runtime")
            worker_contract = getattr(brain_lease, "worker_contract", None)
            if not isinstance(worker_contract, str) or not worker_contract.startswith("sha256:"):
                raise RuntimeError("Local MCP Forge worker contract is unavailable")
            lease_env = {
                LOCAL_MCP_RUNTIME_STATE_ENV: str(write_contract_context.runtime_state_path),
                LOCAL_MCP_RUNTIME_DIR_ENV: str(write_contract_context.runtime_dir),
                LOCAL_MCP_LEASE_ID_ENV: write_contract_context.lease_id,
                LOCAL_MCP_EXPECTED_ENDPOINT_ENV: write_contract_context.expected_endpoint,
                LOCAL_MCP_WRITE_ENABLED_ENV: "1" if write_enabled else "0",
            }
            runtime_env.update(
                runtime_operational_env(
                    brain_url,
                    runtime_dir=config.forge.mcp_brain_runtime_dir,
                )
            )
            forge_env = {
                **runtime_env,
                **lease_env,
                "FORGE_DOCS_READ_BEARER": docs_read_bearer,
            }
            if write_enabled:
                docs_write_bearer = mint_local_forge_docs_service_bearer(platform_secret=runtime_secret)
                # Orphan purge runs synchronously in the guarded stdio Forge process.
                forge_env["FORGE_DOCS_SERVICE_BEARER"] = docs_write_bearer
                worker_env = {
                    **runtime_env,
                    **lease_env,
                    "FORGE_DOCS_SERVICE_BEARER": docs_write_bearer,
                    LOCAL_MCP_WORKER_CONTRACT_ENV: worker_contract,
                    LOCAL_MCP_LAUNCHER_PID_ENV: str(os.getpid()),
                }
                docs_worker, _readiness = _start_docs_worker(worker_env, workspace_root=workspace_root)
            forge_cmd = [sys.executable, "-m", "contextunity.cli.local.forge_process", "mcp"]
            forge_cwd = str(workspace_root)
            read_fd, write_fd = os.pipe()
            try:
                try:
                    os.write(write_fd, b"contextunity-cli-supervised-stdio-v1\n")
                finally:
                    os.close(write_fd)
                forge_cmd.append(f"--supervised-stdio-fd={read_fd}")
                result = _run_forge_with_supervision(
                    forge_cmd,
                    cwd=forge_cwd,
                    env=forge_env,
                    docs_worker=docs_worker,
                    runtime_alive=brain_lease.runtime_alive,
                    embedding_thread=None,
                    pass_fds=(read_fd,),
                    stderr_log=config.forge.mcp_brain_runtime_dir / f"forge-mcp-{os.getpid():016x}.stderr.log",
                )
            finally:
                os.close(read_fd)
        except _TerminationRequested as exc:
            result = 128 + exc.signum
        except _MandatoryWriterExited as exc:
            failure = exc
        except BaseException as exc:
            failure = exc

        termination.tearing_down = True
        cleanup_errors: list[BaseException] = []
        surviving_writers: list[str] = []
        if docs_worker is not None:
            try:
                _terminate_docs_worker(docs_worker)
            except BaseException as exc:
                cleanup_errors.append(exc)
                surviving_writers.append("docs worker")
        if credential_timer is not None:
            credential_timer.cancel()
        if brain_lease is not None:
            if not surviving_writers:
                try:
                    brain_lease.release()
                except BaseException as exc:
                    cleanup_errors.append(exc)
            else:
                cleanup_errors.append(
                    RuntimeError(
                        "Local MCP Brain lease retained while background writers remain active: "
                        + ", ".join(surviving_writers)
                    )
                )
        if termination.signum is not None and result != 128 + termination.signum:
            result = 128 + termination.signum

    failures = ([failure] if failure is not None else []) + cleanup_errors
    if len(failures) == 1:
        raise failures[0]
    if failures:
        raise BaseExceptionGroup("Local MCP STDIO lifecycle and cleanup failed", failures)
    if result is None:
        raise RuntimeError("Local MCP STDIO lifecycle produced no exit status")
    return result


__all__ = ["run_local_mcp_stdio"]
