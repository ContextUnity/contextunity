"""CLI-owned local launcher for the canonical Forge maintenance-job consumer."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Literal

from contextunity.cli.local.mcp_brain_runtime import runtime_write_contract_fingerprint
from contextunity.cli.local.write_contract_guard import LocalMcpBackgroundWriterGuard
from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError
from contextunity.forge.mcp.write_contract import (
    LOCAL_MCP_LEASE_ID_ENV,
    LOCAL_MCP_RUNTIME_STATE_ENV,
    LocalMcpWriteContractContext,
    McpWriteContractUnavailableError,
    require_inherited_local_mcp_write_contract,
)

_READINESS_FD_ENV = "CU_FORGE_JOBS_READINESS_FD"


class _ReadinessReporter:
    """Write at most one bounded startup result to the inherited launcher pipe."""

    def __init__(self) -> None:
        value = (get_env(_READINESS_FD_ENV) or "").strip()
        self._fd = int(value) if value else None
        self._reported = False

    def report(
        self,
        state: Literal["active", "standby", "failure"],
        *,
        code: str | None = None,
    ) -> None:
        if self._fd is None or self._reported:
            return
        self._reported = True
        payload: dict[str, int | str] = {"schema": 1, "state": state}
        if code is not None:
            payload["code"] = code[:80]
        try:
            os.write(self._fd, (json.dumps(payload, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(self._fd)
            self._fd = None


class LocalForgeJobsWorkerGuard(LocalMcpBackgroundWriterGuard):
    """Forge-worker specialization of the shared background-writer guard."""

    def __init__(self, expected_contract: str, *, check_interval_seconds: float = 5.0) -> None:
        super().__init__(
            expected_contract,
            contract_check=require_inherited_local_mcp_write_contract,
            source_fingerprint=runtime_write_contract_fingerprint,
            check_interval_seconds=check_interval_seconds,
        )


def _local_mcp_write_contract_context() -> LocalMcpWriteContractContext:
    """Build the inherited local-MCP writer context for the embedding consumer."""
    state_path = (get_env(LOCAL_MCP_RUNTIME_STATE_ENV) or "").strip()
    lease_id = (get_env(LOCAL_MCP_LEASE_ID_ENV) or "").strip()
    if not state_path or not lease_id:
        raise McpWriteContractUnavailableError()
    return LocalMcpWriteContractContext(runtime_state_path=Path(state_path), lease_id=lease_id)


async def _run_local_forge_jobs_worker(
    *,
    once: bool,
    poll_seconds: float,
    readiness: _ReadinessReporter,
) -> None:
    """Run the queue worker and required `_doc` embedding consumer."""
    from contextunity.cli.local.activation import activate_local_service_config
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop
    from contextunity.forge.jobs.worker import run_worker

    expected_contract = require_inherited_local_mcp_write_contract()
    activate_local_service_config("forge")
    active_guard = LocalForgeJobsWorkerGuard(expected_contract)
    if not active_guard():
        raise McpWriteContractUnavailableError()

    service_bearer = (get_env("FORGE_DOCS_SERVICE_BEARER") or "").strip()
    brain_url = (get_env("CU_BRAIN_GRPC_URL") or "").strip()
    if not service_bearer or not brain_url:
        raise ConfigurationError("Local MCP embedding consumer requires its bounded service configuration")

    active = asyncio.Event()

    def report_readiness(state: Literal["active", "standby"]) -> None:
        readiness.report(state)

    worker = run_worker(
        once=once,
        poll_seconds=poll_seconds,
        active_guard=active_guard,
        worker_contract=expected_contract,
        readiness=report_readiness,
        on_active=active.set,
    )

    async def run_embeddings_after_takeover() -> None:
        await active.wait()
        await run_doc_embedding_loop(
            brain_url=brain_url,
            service_bearer=service_bearer,
            write_contract_context=_local_mcp_write_contract_context(),
        )

    worker_task = asyncio.create_task(worker)
    embedding_task = asyncio.create_task(run_embeddings_after_takeover())
    done, pending = await asyncio.wait(
        {worker_task, embedding_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    for task in done:
        await task


def run_local_forge_jobs_worker(*, once: bool = False, poll_seconds: float = 1.0) -> None:
    """Run the Forge jobs worker with the local-only HMAC verification posture."""
    readiness = _ReadinessReporter()
    try:
        asyncio.run(
            _run_local_forge_jobs_worker(
                once=once,
                poll_seconds=poll_seconds,
                readiness=readiness,
            )
        )
        readiness.report("failure", code="worker_inactive")
    except BaseException as error:
        readiness.report("failure", code=type(error).__name__)
        raise


def main() -> None:
    """Start the long-lived local Forge maintenance-job consumer."""
    run_local_forge_jobs_worker()


if __name__ == "__main__":
    main()
