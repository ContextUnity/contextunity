"""CLI-owned local launcher for the canonical Forge maintenance-job consumer."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Literal, TypedDict

from contextunity.cli.local.mcp_child_lifecycle import launcher_parent_pid, wait_for_launcher_exit
from contextunity.cli.local.write_contract_guard import LocalMcpBackgroundWriterGuard
from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError, ContextUnityError
from contextunity.core.logging import redact_secrets
from contextunity.forge.mcp.write_contract import (
    LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
    LOCAL_MCP_LEASE_ID_ENV,
    LOCAL_MCP_RUNTIME_DIR_ENV,
    LOCAL_MCP_RUNTIME_STATE_ENV,
    LocalMcpWriteContractContext,
    McpWriteContractUnavailableError,
    local_mcp_forge_worker_fingerprint,
    require_inherited_local_mcp_worker_contract,
)


# Compatibility seam for process-supervision tests and downstream launch adapters.
# Its target remains the lease-local semantic worker-token validator.
def require_inherited_local_mcp_write_contract() -> str:
    """Return the inherited lease-local Forge worker token."""
    return require_inherited_local_mcp_worker_contract()


_READINESS_FD_ENV = "CU_FORGE_JOBS_READINESS_FD"
_READINESS_FRAME_LIMIT = 512
_FAILURE_CODE_LIMIT = 80
_FAILURE_MESSAGE_LIMIT = 240
_SAFE_FAILURE_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}\Z")
_SAFE_FAILURE_MESSAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ,.()'/-]{0,239}\Z")
_SENSITIVE_FAILURE_MESSAGE = re.compile(
    r"\b(?:bearer|secret|token|password|key|credential|authorization|environment)\b",
    re.IGNORECASE,
)
_COMPACT_JWT_SHAPED_CREDENTIAL = re.compile(
    r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
)


class _FailureDiagnostic(TypedDict):
    """Bounded typed diagnostic permitted in a failure readiness frame."""

    code: str
    message: str


def _is_safe_failure_code(value: object) -> bool:
    return (
        isinstance(value, str) and len(value) <= _FAILURE_CODE_LIMIT and _SAFE_FAILURE_CODE.fullmatch(value) is not None
    )


def _is_safe_failure_message(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= _FAILURE_MESSAGE_LIMIT
        and _SAFE_FAILURE_MESSAGE.fullmatch(value) is not None
        and _SENSITIVE_FAILURE_MESSAGE.search(value) is None
        and _COMPACT_JWT_SHAPED_CREDENTIAL.search(value) is None
        and redact_secrets(value) == value
    )


def _safe_contextunity_diagnostic(error: ContextUnityError) -> _FailureDiagnostic | None:
    """Return only the stable code and message from a safely shaped typed error."""
    if not _is_safe_failure_code(error.code) or not _is_safe_failure_message(error.message):
        return None
    return {"code": error.code, "message": error.message}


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
        diagnostic: _FailureDiagnostic | None = None,
    ) -> None:
        if self._fd is None or self._reported:
            return
        self._reported = True
        payload: dict[str, object] = {"schema": 1, "state": state}
        if state == "failure":
            failure_code = code if _is_safe_failure_code(code) else "unknown_failure"
            payload["code"] = failure_code
            if (
                diagnostic is not None
                and diagnostic["code"] == failure_code
                and _is_safe_failure_code(diagnostic["code"])
                and _is_safe_failure_message(diagnostic["message"])
            ):
                payload["diagnostic"] = diagnostic
        encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode()
        if len(encoded) > _READINESS_FRAME_LIMIT:
            encoded = b'{"schema":1,"state":"failure","code":"unknown_failure"}\n'
        try:
            os.write(self._fd, encoded)
        finally:
            os.close(self._fd)
            self._fd = None


class LocalForgeJobsWorkerGuard(LocalMcpBackgroundWriterGuard):
    """Forge-worker specialization of the shared background-writer guard."""

    def __init__(self, expected_contract: str, *, check_interval_seconds: float = 5.0) -> None:
        super().__init__(
            expected_contract,
            contract_check=require_inherited_local_mcp_worker_contract,
            source_fingerprint=local_mcp_forge_worker_fingerprint,
            check_interval_seconds=check_interval_seconds,
        )


def _local_mcp_write_contract_context() -> LocalMcpWriteContractContext:
    """Build the inherited local-MCP writer context for the embedding consumer."""
    state_path = (get_env(LOCAL_MCP_RUNTIME_STATE_ENV) or "").strip()
    runtime_dir = (get_env(LOCAL_MCP_RUNTIME_DIR_ENV) or str(Path(state_path).parent)).strip()
    lease_id = (get_env(LOCAL_MCP_LEASE_ID_ENV) or "").strip()
    expected_endpoint = (get_env(LOCAL_MCP_EXPECTED_ENDPOINT_ENV) or get_env("CU_BRAIN_GRPC_URL") or "").strip()
    if not state_path or not runtime_dir or not lease_id or not expected_endpoint:
        raise McpWriteContractUnavailableError()
    return LocalMcpWriteContractContext(
        runtime_state_path=Path(state_path),
        runtime_dir=Path(runtime_dir),
        lease_id=lease_id,
        expected_endpoint=expected_endpoint,
    )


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
    parent_pid = launcher_parent_pid()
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
    launcher_task = asyncio.create_task(wait_for_launcher_exit(parent_pid)) if parent_pid is not None else None
    tasks = {worker_task, embedding_task}
    if launcher_task is not None:
        tasks.add(launcher_task)
    done, pending = await asyncio.wait(
        tasks,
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
    except ContextUnityError as error:
        readiness.report(
            "failure",
            code=error.code,
            diagnostic=_safe_contextunity_diagnostic(error),
        )
        raise
    except BaseException as error:
        readiness.report("failure", code=type(error).__name__)
        raise


def main() -> None:
    """Start the long-lived local Forge maintenance-job consumer."""
    run_local_forge_jobs_worker()


if __name__ == "__main__":
    main()
