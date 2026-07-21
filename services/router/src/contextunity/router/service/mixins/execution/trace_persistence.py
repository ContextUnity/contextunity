"""Brain execution trace persistence adapter."""

from __future__ import annotations

from typing import TypeGuard

from contextunity.core import ContextToken
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.types import JsonDict
from contextunity.core.types import is_object_list as _is_object_list

from contextunity.router.cortex.types.project import RuntimeEvidenceTraceSummary
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.modules.tools.schemas import TotalTokenUsage
from contextunity.router.service.mixins.execution.execution_trace_finalization import (
    BrainExecutionTraceFinalizer,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    extract_answer as _trace_extract_answer,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    merge_token_usage as _trace_merge_token_usage,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    GraphInput,
    GraphResult,
    SecurityFlags,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.shield_check import ShieldCheckResult


class _FacadeLogger:
    """Forward warnings through the legacy facade's live logger."""

    def warning(self, event: str, *args: object, exc_info: bool = False) -> None:
        from contextunity.router.service.mixins.execution import helpers

        helpers.logger.warning(event, *args, exc_info=exc_info)


logger = _FacadeLogger()


def merge_token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers.merge_token_usage
    if resolver is merge_token_usage:
        resolver = _trace_merge_token_usage
    return resolver(auto_tracer, state)


def extract_answer(result: GraphResult) -> str:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    resolver = helpers.extract_answer
    if resolver is extract_answer:
        resolver = _trace_extract_answer
    return resolver(result)


def _build_security_flags(
    guard_result: ShieldCheckResult | None,
    provenance: list[str],
    error: str,
) -> SecurityFlags:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    return helpers.call_legacy_build_security_flags(guard_result, provenance, error)


def _clean_for_trace(metadata: ExecutionMetadata) -> ExecutionMetadata:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    return helpers.call_legacy_clean_for_trace(metadata)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    """Resolve through the legacy facade so its monkeypatch seam remains live."""
    from contextunity.router.service.mixins.execution import helpers

    guard = helpers.is_object_list
    if guard is is_object_list:
        guard = _is_object_list
    return guard(value)


async def log_execution_trace(
    *,
    auto_tracer: BrainAutoTracer,
    result: GraphResult,
    token: ContextToken | None,
    tenant_id: str,
    params: ExecuteAgentPayload,
    metadata: ExecutionMetadata,
    effective_user_id: str | None,
    graph_name: str,
    wall_ms: int,
    last_user_msg: str,
    guard_result: ShieldCheckResult | None,
    execution_input: GraphInput,
    stream: bool = False,
    error: str = "",
    terminal_snapshot: TerminalTraceSnapshot | None = None,
) -> TraceFinalizationReceipt | None:
    """Log execution trace to Brain via brain_trace_tools.

    Calls the underlying async function directly (not via LangChain ainvoke)
    because this is an infrastructure call — LangChain schema validation on
    TypedDict annotations (ToolCallSummary, TotalTokenUsage) causes
    ``'dict' object is not callable`` errors.

    Terminal persistence never writes conversation conversation_records. The ``stream``
    flag is retained only for the bounded legacy rollback adapter signature.
    """
    if terminal_snapshot is not None:
        identity = terminal_snapshot.identity
        if identity.tenant_id != tenant_id or identity.graph_id != graph_name:
            raise ValueError("terminal trace identity does not match persistence input")
        session_raw = metadata.get("session_id")
        session_id = session_raw if isinstance(session_raw, str) and session_raw else None
        return await BrainExecutionTraceFinalizer().finalize(
            terminal_snapshot,
            agent_id=params.agent_id or graph_name,
            session_id=session_id,
            user_id=effective_user_id,
        )

    try:
        from contextunity.router.modules.tools.brain_trace_tools import (
            log_execution_trace as _trace_fn,
        )

        token_usage = merge_token_usage(auto_tracer, result)
        base_prov: list[str] = (
            list(token.provenance) if token and hasattr(token, "provenance") else []
        )
        raw_prov = metadata.get("_inner_provenance")
        inner_prov: list[str] = []
        if raw_prov:
            inner_prov = [entry for entry in raw_prov if isinstance(entry, str)]

        provenance_flat = base_prov + inner_prov

        steps_list: list[JsonDict] = []
        if error:
            metadata["graph_error"] = error
            failure_step: JsonDict = {
                "step": len(steps_list),
                "iteration": 0,
                "type": "tool_result",
                "tool": "graph_failure",
                "status": "error",
                "result": error,
            }
            steps_list.append(failure_step)

        final_answer = extract_answer(result)
        sec_flags = _build_security_flags(guard_result, inner_prov, error)

        trace_user_id = effective_user_id or "platform"
        trace_metadata = _clean_for_trace(metadata)
        trace_metadata["user_id"] = trace_user_id
        if terminal_snapshot is not None:
            identity = terminal_snapshot.identity
            if identity.tenant_id != tenant_id or identity.graph_id != graph_name:
                raise ValueError("terminal trace identity does not match persistence input")
            trace_metadata["tenant_id"] = identity.tenant_id
            trace_metadata["project_id"] = identity.project_id
            trace_metadata["graph_name"] = identity.graph_id
            trace_metadata["run_id"] = str(identity.run_id)
            trace_metadata["trace_id"] = str(identity.trace_id)
            if identity.registration_hash is not None:
                trace_metadata["registration_hash"] = identity.registration_hash.value
            trace_metadata["terminal_status"] = terminal_snapshot.terminal_status
            trace_metadata["terminal_reason"] = terminal_snapshot.terminal_reason.value
            control = terminal_snapshot.control_evidence
            runtime_evidence: RuntimeEvidenceTraceSummary = {
                "run_id": str(identity.run_id),
                "trace_id": str(identity.trace_id),
                "registration_hash": (
                    identity.registration_hash.value
                    if identity.registration_hash is not None
                    else None
                ),
                "terminal_status": terminal_snapshot.terminal_status,
                "terminal_reason": terminal_snapshot.terminal_reason.value,
                "node_attempts": control.node_attempts,
                "failed_node_attempts": control.failed_node_attempts,
                "model_attempts": control.model_attempts,
                "failed_model_attempts": control.failed_model_attempts,
                "tool_attempts": control.tool_attempts,
                "failed_tool_attempts": control.failed_tool_attempts,
                "graph_cycles": control.graph_cycles,
                "input_tokens": control.input_tokens,
                "output_tokens": control.output_tokens,
                "cost_micros": control.cost_micros,
                "progress_hashes": [item.value for item in control.progress_hashes],
                "stagnation_hashes": [item.value for item in control.stagnation_hashes],
                "contribution_refs": [str(item.ref_id) for item in control.contribution_refs],
                "invalid_contribution_refs": [
                    str(item.ref_id) for item in control.invalid_contribution_refs
                ],
                "fault_refs": [str(item.ref_id) for item in control.fault_refs],
                "effect_receipt_refs": [str(item.ref_id) for item in control.effect_receipt_refs],
            }
            trace_metadata["runtime_evidence"] = runtime_evidence

        messages_raw = execution_input.get("messages")
        msg_count = len(messages_raw) if is_object_list(messages_raw) else 0

        # _trace_fn is a LangChain @tool (StructuredTool). We call the raw
        # coroutine directly to skip schema validation that chokes on TypedDict.
        from collections.abc import Awaitable

        _coro_obj = getattr(_trace_fn, "coroutine", None)
        if not callable(_coro_obj):
            logger.warning("Trace logging skipped: brain_trace_tools coroutine unavailable")
            return
        trace_coro = _coro_obj
        trace_result = trace_coro(
            tenant_id=tenant_id,
            agent_id=params.agent_id or "",
            session_id=str(metadata.get("session_id", "")),
            user_id=trace_user_id,
            graph_name=graph_name,
            tool_calls=auto_tracer.get_tool_calls_summary(),
            token_usage=token_usage,
            timing_ms=wall_ms,
            steps=steps_list,
            platform=str(metadata.get("platform", "")),
            model_key=str(metadata.get("model_key", "")),
            iterations=1,
            message_count=msg_count,
            user_query="",
            final_answer=final_answer,
            metadata=trace_metadata,
            provenance=provenance_flat,
            security_flags=sec_flags,
            # Stream runs skip the additional conversation history-memory write. Unary
            # runs record the conversation_record.
            record_conversation=False,
        )
        if isinstance(trace_result, Awaitable):
            await trace_result
    except Exception as tr_err:  # graceful-degrade: trace error must not crash execution
        logger.warning("Trace logging failed: %s", tr_err, exc_info=True)
    return None


__all__ = ["log_execution_trace"]
