"""CLI-owned local launcher for the canonical Forge maintenance-job consumer."""

from __future__ import annotations

import asyncio

from contextunity.cli.local.mcp_brain_runtime import runtime_write_contract_fingerprint
from contextunity.cli.local.write_contract_guard import LocalMcpBackgroundWriterGuard
from contextunity.forge.mcp.write_contract import (
    McpWriteContractUnavailableError,
    require_inherited_local_mcp_write_contract,
)


class LocalForgeJobsWorkerGuard(LocalMcpBackgroundWriterGuard):
    """Forge-worker specialization of the shared background-writer guard."""

    def __init__(self, expected_contract: str, *, check_interval_seconds: float = 5.0) -> None:
        super().__init__(
            expected_contract,
            contract_check=require_inherited_local_mcp_write_contract,
            source_fingerprint=runtime_write_contract_fingerprint,
            check_interval_seconds=check_interval_seconds,
        )


def run_local_forge_jobs_worker(*, once: bool = False, poll_seconds: float = 1.0) -> None:
    """Run the Forge jobs worker with the local-only HMAC verification posture."""
    from contextunity.cli.local.activation import activate_local_service_config
    from contextunity.forge.jobs.worker import run_worker

    expected_contract = require_inherited_local_mcp_write_contract()
    activate_local_service_config("forge")
    active_guard = LocalForgeJobsWorkerGuard(expected_contract)
    if not active_guard():
        raise McpWriteContractUnavailableError()
    asyncio.run(
        run_worker(
            once=once,
            poll_seconds=poll_seconds,
            active_guard=active_guard,
            worker_contract=expected_contract,
        )
    )


def main() -> None:
    """Start the long-lived local Forge maintenance-job consumer."""
    run_local_forge_jobs_worker()


if __name__ == "__main__":
    main()
