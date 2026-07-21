"""Shared exactly-once runtime-evidence finalizer for secured execution paths."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import replace

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.exceptions import SecurityError, StorageError
from contextunity.core.sdk.responses import TraceFinalizationReceipt

from contextunity.router.core.config import get_core_config
from contextunity.router.cortex.router_censor_runtime import (
    RouterCensorHardAbort,
    RouterCensorHumanReviewRequired,
    RouterCensorReplanRequested,
    RouterCensorSoftAbort,
)
from contextunity.router.cortex.router_chronos import RouterChronosError
from contextunity.router.cortex.task_dag import TaskDagLifecycleError
from contextunity.router.modules.observability.external_telemetry_runtime import (
    export_terminal_trace_optional,
)
from contextunity.router.modules.observability.run_evidence import (
    EvidenceHash,
    FinalVerdict,
    PromptEvidence,
    TerminalReason,
    TerminalTraceSnapshot,
    redact_prompt_preview,
)
from contextunity.router.modules.observability.run_recorder_port import TerminalStatus
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    RuntimeEvidenceSetup,
    reset_runtime_evidence,
)
from contextunity.router.service.mixins.execution.trace_persistence import (
    log_execution_trace,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    GraphInput,
    GraphResult,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.shield_check import ShieldCheckResult

logger = get_contextunit_logger(__name__)

TERMINAL_PERSISTENCE_ATTEMPTS = 2


class TerminalTracePersistenceError(StorageError):
    """Safe typed signal that a terminal run has no durable Brain receipt."""

    code = "TRACE_PERSISTENCE_UNAVAILABLE"
    message = "Terminal execution evidence could not be persisted"


def _trusted_provenance(token: ContextToken | None) -> tuple[str, ...]:
    codes = ["router:secured-execution"]
    if token is None:
        return tuple(codes)
    codes.append("auth:verified-token")
    if len(token.provenance) > 1:
        codes.append("auth:delegated-token")
    return tuple(codes)


def _trusted_security_codes(
    token: ContextToken | None,
    guard_result: ShieldCheckResult | None,
) -> tuple[str, ...]:
    codes = ["auth:verified" if token is not None else "auth:not-available"]
    if guard_result is None:
        codes.append("shield:not-evaluated")
    elif guard_result.mode == "passthrough":
        codes.append("shield:disabled")
    elif guard_result.blocked:
        codes.append("shield:blocked")
    else:
        codes.append("shield:allowed")
    return tuple(codes)


def _persistence_error(
    *,
    terminal_status: TerminalStatus,
    terminal_reason: TerminalReason,
    trace_id: str | None,
) -> TerminalTracePersistenceError:
    return TerminalTracePersistenceError(
        terminal_status=terminal_status,
        terminal_reason=terminal_reason.value,
        trace_id=trace_id or "unavailable",
        attempts=TERMINAL_PERSISTENCE_ATTEMPTS,
    )


def _receipt_matches_snapshot(
    receipt: TraceFinalizationReceipt | None,
    snapshot: TerminalTraceSnapshot,
) -> bool:
    return (
        receipt is not None
        and receipt["trace_id"] == str(snapshot.identity.trace_id)
        and receipt["graph_run_id"] == str(snapshot.identity.run_id)
    )


def _terminal_outcome(
    failure: BaseException | None,
) -> tuple[TerminalStatus, TerminalReason]:
    if isinstance(failure, asyncio.CancelledError):
        return "cancelled", TerminalReason.CANCELLED
    if isinstance(failure, RouterCensorReplanRequested):
        return "failed", TerminalReason.REPLAN_REQUESTED
    if isinstance(failure, RouterCensorHumanReviewRequired):
        return "failed", TerminalReason.HUMAN_REVIEW_REQUIRED
    if isinstance(failure, (RouterCensorSoftAbort, RouterCensorHardAbort)):
        return "failed", TerminalReason.BLOCKED
    if isinstance(failure, RouterChronosError):
        return "failed", TerminalReason.BUDGET_EXHAUSTED
    if isinstance(failure, (SecurityError, TaskDagLifecycleError)):
        return "failed", TerminalReason.BLOCKED
    if failure is not None:
        return "failed", TerminalReason.FAILED
    return "succeeded", TerminalReason.VERIFIED_SUCCESS


def _build_final_verdict(
    snapshot: TerminalTraceSnapshot,
    setup: RuntimeEvidenceSetup,
) -> FinalVerdict:
    censor = setup.router_censor
    if censor is None:
        raise SecurityError("final verdict requires the resolved RouterCensor")
    control = snapshot.control_evidence
    refs = (
        f"policy:{censor.policy.policy_digest.value}",
        f"verifier:{censor.policy.verifier_ref}",
        *(f"progress:{item.value}" for item in control.progress_hashes),
    )
    material = {
        "trace_id": str(snapshot.identity.trace_id),
        "graph_run_id": str(snapshot.identity.run_id),
        "terminal_status": snapshot.terminal_status,
        "terminal_reason": snapshot.terminal_reason.value,
        "verifier_ref": censor.policy.verifier_ref,
        "verifier_evidence_refs": refs,
        "fault_class": censor.final_fault_class,
        "attribution_candidates": [str(item) for item in censor.attribution_candidates],
        "node_attempts": control.node_attempts,
        "model_attempts": control.model_attempts,
        "tool_attempts": control.tool_attempts,
        "input_tokens": control.input_tokens,
        "output_tokens": control.output_tokens,
        "cost_micros": control.cost_micros,
        "duration_ms": snapshot.duration_ms,
    }
    digest = hashlib.sha256(
        json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return FinalVerdict(
        verdict_digest=EvidenceHash(digest),
        terminal_status=snapshot.terminal_status,
        terminal_reason=snapshot.terminal_reason,
        verifier_ref=censor.policy.verifier_ref,
        verifier_evidence_refs=refs,
        fault_class=censor.final_fault_class,
        attribution_candidates=censor.attribution_candidates,
        node_attempts=control.node_attempts,
        model_attempts=control.model_attempts,
        tool_attempts=control.tool_attempts,
        input_tokens=control.input_tokens,
        output_tokens=control.output_tokens,
        cost_micros=control.cost_micros,
        duration_ms=snapshot.duration_ms,
    )


def _gate_off_error(failure: BaseException | None) -> str:
    if isinstance(failure, asyncio.CancelledError):
        return "cancelled"
    return "execution_error" if failure is not None else ""


async def finalize_runtime_evidence(
    *,
    setup: RuntimeEvidenceSetup,
    failure: BaseException | None,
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
) -> TerminalTraceSnapshot | None:
    """Close one recorder and submit its immutable terminal snapshot to Brain.

    Repeated submission is intentional: durable Brain digest/idempotency rules
    decide whether the request creates a trace or is an identical duplicate.
    """
    terminal_status, terminal_reason = _terminal_outcome(failure)
    final_enabled = get_core_config().verdict.final_enabled
    if (
        final_enabled
        and terminal_status == "succeeded"
        and setup.run_recorder is not None
        and not setup.run_recorder.control_snapshot().progress_hashes
    ):
        terminal_status = "failed"
        terminal_reason = TerminalReason.HUMAN_REVIEW_REQUIRED
    try:
        recorder = setup.run_recorder
        if recorder is None:
            error = _gate_off_error(failure)
            try:
                await log_execution_trace(
                    auto_tracer=setup.auto_tracer,
                    result=result,
                    token=token,
                    tenant_id=tenant_id,
                    params=params,
                    metadata=metadata,
                    effective_user_id=effective_user_id,
                    graph_name=graph_name,
                    wall_ms=wall_ms,
                    last_user_msg=last_user_msg,
                    guard_result=guard_result,
                    execution_input=execution_input,
                    stream=stream,
                    error=error,
                )
            except BaseException as persistence_error:
                if failure is None:
                    raise
                _ = persistence_error
                raise _persistence_error(
                    terminal_status=terminal_status,
                    terminal_reason=terminal_reason,
                    trace_id=None,
                ) from None
            return None

        if recorder is not setup.auto_tracer:
            raise RuntimeError("runtime recorder and trace adapter must be one object")
        error = "" if failure is None else terminal_reason.value
        snapshot = recorder.close(
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
            duration_ms=wall_ms,
            prompt_evidence=(
                PromptEvidence(
                    role="user",
                    redacted_preview=redact_prompt_preview(last_user_msg),
                ),
            )
            if last_user_msg
            else (),
            provenance=_trusted_provenance(token),
            security_flags=_trusted_security_codes(token, guard_result),
        )
        if final_enabled:
            snapshot = replace(snapshot, final_verdict=_build_final_verdict(snapshot, setup))
        for attempt in range(1, TERMINAL_PERSISTENCE_ATTEMPTS + 1):
            try:
                receipt = await log_execution_trace(
                    auto_tracer=setup.auto_tracer,
                    result=result,
                    token=token,
                    tenant_id=tenant_id,
                    params=params,
                    metadata=metadata,
                    effective_user_id=effective_user_id,
                    graph_name=graph_name,
                    wall_ms=wall_ms,
                    last_user_msg=last_user_msg,
                    guard_result=guard_result,
                    execution_input=execution_input,
                    stream=stream,
                    error=error,
                    terminal_snapshot=snapshot,
                )
                if _receipt_matches_snapshot(receipt, snapshot):
                    try:
                        export_terminal_trace_optional(
                            snapshot,
                            agent_id=params.agent_id,
                            session_id=(
                                metadata.get("session_id")
                                if isinstance(metadata.get("session_id"), str)
                                else None
                            ),
                            metadata=metadata,
                            selection=setup.telemetry_selection,
                            model_io_projections=(
                                setup.model_io_projection_buffer.snapshot()
                                if setup.model_io_projection_buffer is not None
                                else None
                            ),
                        )
                    except Exception as export_error:
                        logger.warning(
                            "Optional external telemetry initialization failed (type=%s)",
                            type(export_error).__name__,
                        )
                    return snapshot
            except (Exception, asyncio.CancelledError):
                pass
            logger.warning(
                "Terminal trace persistence attempt %s/%s failed",
                attempt,
                TERMINAL_PERSISTENCE_ATTEMPTS,
            )
        raise _persistence_error(
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
            trace_id=str(snapshot.identity.trace_id),
        ) from None
    except TerminalTracePersistenceError:
        raise
    except Exception as finalization_error:
        if failure is None:
            raise
        logger.error(
            "Runtime evidence finalization failed while preserving primary failure: %s",
            finalization_error,
        )
        return None
    finally:
        try:
            reset_runtime_evidence(setup)
        except Exception as context_error:
            if failure is None:
                raise
            logger.error(
                "Runtime evidence context reset failed while preserving primary failure: %s",
                context_error,
            )


__all__ = ["finalize_runtime_evidence"]
