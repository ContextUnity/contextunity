"""STDIO Forge MCP launcher with a cross-process leased local Brain."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from types import FrameType
from typing import Generator, NoReturn, Protocol

from contextunity.cli.local.env import build_service_command
from contextunity.cli.local.forge import (
    FORGE_JOBS_WORKER_COMMAND,
    build_forge_subprocess_env,
    require_forge_docs_service_bearer,
    require_forge_operator_bearer,
)


class _TerminationRequested(BaseException):
    """Translate an OS termination signal into normal launcher unwinding."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


class _MandatoryWriterExited(RuntimeError):
    """Identify the writer already reaped by live Forge supervision."""

    def __init__(self, owner: str, message: str) -> None:
        super().__init__(message)
        self.owner = owner


class _EmbeddingThread(Protocol):
    def is_alive(self) -> bool: ...

    def stop(self) -> None: ...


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


def _start_docs_worker(env: dict[str, str]) -> subprocess.Popen[bytes]:
    """Start the stdio launcher's independently owned queue consumer."""
    return subprocess.Popen(
        list(FORGE_JOBS_WORKER_COMMAND),
        env=env,
        stdout=sys.stderr,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def _signal_docs_worker(proc: subprocess.Popen[bytes], signum: signal.Signals) -> None:
    try:
        os.killpg(proc.pid, signum)
    except ProcessLookupError:
        return
    except OSError:
        try:
            proc.send_signal(signum)
        except OSError:
            return


def _terminate_owned_process(proc: subprocess.Popen[bytes], *, owner: str) -> None:
    """Boundedly terminate and reap one owned process group."""
    if proc.poll() is not None:
        return
    _signal_docs_worker(proc, signal.SIGTERM)
    try:
        _ = proc.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        _signal_docs_worker(proc, signal.SIGKILL)
    try:
        _ = proc.wait(timeout=2)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"Local MCP {owner} pid {proc.pid} is still running") from error


def _terminate_docs_worker(proc: subprocess.Popen[bytes]) -> None:
    """Boundedly terminate and reap the owned worker process group."""
    _terminate_owned_process(proc, owner="docs worker")


def _run_forge_with_supervision(
    command: list[str],
    *,
    cwd: str | None,
    env: dict[str, str],
    docs_worker: subprocess.Popen[bytes] | None,
    embedding_thread: _EmbeddingThread | None,
) -> int:
    """Run Forge while continuously supervising mandatory background writers."""
    forge = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        start_new_session=True,
    )
    try:
        while True:
            forge_status = forge.poll()
            if forge_status is not None:
                return forge_status
            if docs_worker is not None:
                worker_status = docs_worker.poll()
                if worker_status is not None:
                    raise _MandatoryWriterExited(
                        "docs worker",
                        f"Local MCP docs worker exited unexpectedly with status {worker_status}",
                    )
            if embedding_thread is not None and not embedding_thread.is_alive():
                try:
                    embedding_thread.stop()
                except BaseException as error:
                    raise _MandatoryWriterExited(
                        "embedding thread",
                        "Local MCP document embedding consumer stopped unexpectedly",
                    ) from error
                raise _MandatoryWriterExited(
                    "embedding thread",
                    "Local MCP document embedding consumer stopped unexpectedly",
                )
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
    previous_handlers = {
        signum: signal.signal(signum, state.request) for signum in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        yield state
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_local_mcp_stdio() -> int:
    """Run Forge MCP over stdio, reusing Brain or owning one temporary Brain process."""
    from contextunity.cli.local.runtime_env import (
        build_mcp_runtime_env_overrides,
        mcp_runtime_environment,
    )

    mcp_env_overrides = build_mcp_runtime_env_overrides()
    with mcp_runtime_environment():
        return _run_local_mcp_stdio(mcp_env_overrides=mcp_env_overrides)


def _run_local_mcp_stdio(*, mcp_env_overrides: dict[str, str] | None = None) -> int:
    """Run the MCP subprocesses with resolved environment already applied."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.runtime_env import local_mcp_brain_url
    from contextunity.worker.config import reset_config as reset_worker_config

    reset_worker_config()

    config = get_cli_config()
    brain_url = local_mcp_brain_url()
    from contextunity.cli.local.mcp_brain_runtime import acquire_brain_lease, runtime_state_path
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_WRITE_ENABLED_ENV,
        LocalMcpWriteContractContext,
    )

    brain_lease = None
    embedding_thread = None
    docs_worker = None
    result: int | None = None
    failure: BaseException | None = None
    write_contract_context: LocalMcpWriteContractContext | None = None
    with _termination_signals_as_exceptions() as termination:
        try:
            forge_env = build_forge_subprocess_env(
                mode="subprocess",
                env_overrides=mcp_env_overrides,
            )
            require_forge_operator_bearer(env=forge_env, purpose="Local Forge MCP")
            brain_lease = acquire_brain_lease(
                brain_url,
                runtime_dir=config.forge.mcp_brain_runtime_dir,
            )
            lease_id = getattr(brain_lease, "lease_id", None)
            if isinstance(lease_id, str) and lease_id:
                write_contract_context = LocalMcpWriteContractContext(
                    runtime_state_path=runtime_state_path(
                        brain_url,
                        runtime_dir=config.forge.mcp_brain_runtime_dir,
                    ),
                    lease_id=lease_id,
                )
                forge_env.update(
                    {
                        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": str(write_contract_context.runtime_state_path),
                        "CU_FORGE_LOCAL_MCP_LEASE_ID": write_contract_context.lease_id,
                    }
                )
            write_enabled = bool(getattr(brain_lease, "write_enabled", False))
            forge_env[LOCAL_MCP_WRITE_ENABLED_ENV] = "1" if write_enabled else "0"
            if config.forge.mcp_doc_embeddings_enabled and write_enabled:
                from contextunity.cli.local.doc_embeddings import start_doc_embedding_thread

                embedding_thread = start_doc_embedding_thread(
                    brain_url=brain_url,
                    write_contract_context=write_contract_context,
                )

            if write_enabled:
                require_forge_docs_service_bearer(forge_env)
                docs_worker = _start_docs_worker(forge_env)
            forge_cmd, forge_cwd = build_service_command("forge-mcp")
            forge_cmd = [arg for arg in forge_cmd if arg != "--http"]
            result = _run_forge_with_supervision(
                forge_cmd,
                cwd=forge_cwd,
                env=forge_env,
                docs_worker=docs_worker,
                embedding_thread=embedding_thread,
            )
        except _MandatoryWriterExited as error:
            if error.owner == "docs worker":
                docs_worker = None
            elif error.owner == "embedding thread":
                embedding_thread = None
            failure = error
        except _TerminationRequested as error:
            result = 128 + error.signum
        except BaseException as error:
            failure = error

        termination.tearing_down = True
        cleanup_errors: list[BaseException] = []
        surviving_writers: list[str] = []
        if docs_worker is not None:
            worker_status: int | None = None
            try:
                worker_status = docs_worker.poll()
            except BaseException as error:
                cleanup_errors.append(error)
            if worker_status is not None:
                cleanup_errors.append(
                    RuntimeError(f"Local MCP docs worker exited unexpectedly with status {worker_status}")
                )
            else:
                try:
                    _terminate_docs_worker(docs_worker)
                except BaseException as error:
                    cleanup_errors.append(error)
                    try:
                        if docs_worker.poll() is None:
                            surviving_writers.append("docs worker")
                    except BaseException as poll_error:
                        cleanup_errors.append(poll_error)
                        surviving_writers.append("docs worker")
        if embedding_thread is not None:
            try:
                embedding_thread.stop()
            except BaseException as error:
                cleanup_errors.append(error)
                try:
                    if embedding_thread.is_alive():
                        surviving_writers.append("embedding thread")
                except BaseException as liveness_error:
                    cleanup_errors.append(liveness_error)
                    surviving_writers.append("embedding thread")
        if brain_lease is not None:
            if not surviving_writers:
                try:
                    brain_lease.release()
                except BaseException as error:
                    cleanup_errors.append(error)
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
