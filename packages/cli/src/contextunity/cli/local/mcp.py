"""STDIO Forge MCP launcher with a cross-process leased local Brain."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from contextlib import contextmanager
from types import FrameType
from typing import Generator, NoReturn

from contextunity.cli.local.env import build_service_command
from contextunity.cli.local.forge import (
    FORGE_JOBS_WORKER_COMMAND,
    build_forge_subprocess_env,
    require_forge_operator_bearer,
)


class _TerminationRequested(BaseException):
    """Translate an OS termination signal into normal launcher unwinding."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


def _request_termination(signum: int, _frame: FrameType | None) -> NoReturn:
    raise _TerminationRequested(signum)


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


def _terminate_docs_worker(proc: subprocess.Popen[bytes]) -> None:
    """Boundedly terminate and reap the owned worker process group."""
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
    except subprocess.TimeoutExpired:
        return


@contextmanager
def _termination_signals_as_exceptions() -> Generator[None]:
    """Ensure TERM/INT execute lease cleanup before the launcher exits."""
    previous_handlers = {
        signum: signal.signal(signum, _request_termination) for signum in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        yield
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_local_mcp_stdio() -> int:
    """Run Forge MCP over stdio, reusing Brain or owning one temporary Brain process."""
    from contextunity.cli.local.runtime_env import mcp_runtime_environment

    with mcp_runtime_environment():
        return _run_local_mcp_stdio()


def _run_local_mcp_stdio() -> int:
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
    write_contract_context: LocalMcpWriteContractContext | None = None
    try:
        try:
            with _termination_signals_as_exceptions():
                forge_env = build_forge_subprocess_env(mode="subprocess")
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
                    docs_worker = _start_docs_worker(forge_env)
                forge_cmd, forge_cwd = build_service_command("forge-mcp")
                forge_cmd = [arg for arg in forge_cmd if arg != "--http"]
                completed = subprocess.run(
                    forge_cmd,
                    cwd=forge_cwd,
                    env=forge_env,
                    check=False,
                )
        except _TerminationRequested as exc:
            return 128 + exc.signum
        else:
            return completed.returncode
    finally:
        if docs_worker is not None:
            _terminate_docs_worker(docs_worker)
        if embedding_thread is not None:
            embedding_thread.stop()
        if brain_lease is not None:
            brain_lease.release()


__all__ = ["run_local_mcp_stdio"]
