"""Local `_doc` embedding consumer owned by the MCP launcher lifecycle."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.payload import get_str

if TYPE_CHECKING:
    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext


_DOC_TENANT = "_doc"
_IDLE_SECONDS = 0.25


def _brain_client(host: str | None = None):
    """Create an operator-bearer Brain client without minting credentials."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.activation import activate_local_service_config
    from contextunity.core.operator_credentials import load_profile_token
    from contextunity.forge.auth.operator_bearer import resolve_context_token_from_bearer
    from contextunity.forge.config import get_config as get_forge_config
    from contextunity.forge.lab.brain_client import OperatorBrainClient

    activate_local_service_config("forge")
    bearer = (load_profile_token() or "").strip()
    if not bearer:
        raise ConfigurationError("Local MCP embedding runtime requires local operator credentials")
    token = resolve_context_token_from_bearer(bearer, get_forge_config())
    if token is None:
        raise ConfigurationError("Local operator bearer could not be parsed")
    return OperatorBrainClient(
        host=host or get_cli_config().brain_url,
        token=token,
        bearer=bearer,
    )


def _background_writer_guard(
    context: LocalMcpWriteContractContext | None,
) -> Callable[[], bool] | None:
    """Build a five-second lease/source guard only for managed local MCP writers."""
    from contextunity.cli.local.write_contract_guard import LocalMcpBackgroundWriterGuard
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    expected_contract = require_local_mcp_write_contract(context)
    if expected_contract is None:
        return None

    def _contract_check() -> str:
        current = require_local_mcp_write_contract(context)
        if current is None:
            raise McpWriteContractUnavailableError()
        return current

    guard = LocalMcpBackgroundWriterGuard(
        expected_contract,
        contract_check=_contract_check,
    )
    if not guard():
        raise McpWriteContractUnavailableError()
    return guard


async def run_doc_embedding_loop(
    *,
    brain_url: str | None = None,
    stop_requested: Callable[[], bool] | None = None,
    on_ready: Callable[[], None] | None = None,
    write_contract_context: LocalMcpWriteContractContext | None = None,
) -> None:
    """Drain Brain-owned `_doc` embedding jobs until the MCP lifecycle stops."""
    active_guard = _background_writer_guard(write_contract_context)
    should_stop = stop_requested or (lambda: False)
    brain = _brain_client(brain_url) if brain_url is not None else _brain_client()
    try:
        capability = await brain.get_embedding_capability(tenant_id=_DOC_TENANT)
        if get_str(capability, "status") != "ready":
            reason = get_str(capability, "reason_code") or "embedding_unavailable"
            raise ConfigurationError(f"Local MCP document embeddings unavailable: {reason}")
        if on_ready is not None:
            on_ready()

        while not should_stop():
            from contextunity.worker.jobs.embedding_enrichment_runtime import (
                run_embedding_enrichment,
                workflow_request_for_tenant,
            )

            result = await run_embedding_enrichment(
                workflow_request_for_tenant(_DOC_TENANT),
                brain=brain,
                active_guard=active_guard,
            )
            if result.status != "completed":
                raise ConfigurationError(
                    f"Local MCP document embedding consumer rejected: {result.reason or result.status}"
                )
            if result.claimed == 0:
                await asyncio.sleep(_IDLE_SECONDS)
    finally:
        await brain.close()


@dataclass(slots=True)
class DocEmbeddingThread:
    """Thread handle for the blocking STDIO MCP launcher."""

    _stop: threading.Event
    _thread: threading.Thread
    _errors: list[BaseException]

    def is_alive(self) -> bool:
        """Return whether the writer can still use its inherited lease."""
        return self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        if self.is_alive():
            raise RuntimeError("Local MCP document embedding thread is still running")
        if self._errors:
            raise self._errors[0]


def start_doc_embedding_thread(
    *,
    brain_url: str | None = None,
    write_contract_context: LocalMcpWriteContractContext | None = None,
) -> DocEmbeddingThread:
    """Start the shared async consumer inside the current CLI process."""
    stop = threading.Event()
    ready = threading.Event()
    errors: list[BaseException] = []

    def _run() -> None:
        try:
            asyncio.run(
                run_doc_embedding_loop(
                    brain_url=brain_url,
                    stop_requested=stop.is_set,
                    on_ready=ready.set,
                    write_contract_context=write_contract_context,
                )
            )
        except BaseException as exc:
            errors.append(exc)
            ready.set()

    thread = threading.Thread(target=_run, name="contextunity-doc-embeddings", daemon=True)
    handle = DocEmbeddingThread(stop, thread, errors)
    thread.start()
    if not ready.wait(timeout=10):
        startup_error = RuntimeError("Local MCP document embedding runtime did not become ready")
        try:
            handle.stop()
        except BaseException as cleanup_error:
            raise BaseExceptionGroup(
                "Local MCP document embedding startup and cleanup failed",
                [startup_error, cleanup_error],
            )
        raise startup_error
    if errors:
        try:
            handle.stop()
        except BaseException as error:
            raise RuntimeError("Local MCP document embedding runtime failed to start") from error
    return handle


__all__ = ["DocEmbeddingThread", "run_doc_embedding_loop", "start_doc_embedding_thread"]
