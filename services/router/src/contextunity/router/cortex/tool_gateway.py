"""The sole Router runtime gateway for tool-effect receipts.

Platform/federated executors and tool-bound agents use this narrow adapter to
make retry safety explicit.  It records only closed ids/digests in the shared
RunRecorder and never serializes inputs, result payloads, or exception text.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from typing import Generic, TypeGuard, TypeVar
from uuid import UUID, uuid4

from contextunity.core.faults import classify_exception
from contextunity.core.parsing import json_dumps
from contextunity.core.types import is_json_value

from contextunity.router.cortex.udb_reporter import report_tool_invocation_failure_evidence
from contextunity.router.modules.observability.evidence_validation import (
    validate_canonical_identifier,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity
from contextunity.router.modules.observability.run_recorder_port import RunRecorder
from contextunity.router.modules.observability.tool_effects import (
    EffectState,
    ToolAdapterOutcome,
    ToolAdapterTerminalError,
    ToolEffectReceipt,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
    get_active_runtime_evidence_identity,
    get_active_secured_node_attempt,
)

T = TypeVar("T")


def _is_adapter_outcome(
    value: T | ToolAdapterOutcome[T],
) -> TypeGuard[ToolAdapterOutcome[T]]:
    return isinstance(value, ToolAdapterOutcome)


def _is_plain_outcome(
    value: T | ToolAdapterOutcome[T],
) -> TypeGuard[T]:
    return not isinstance(value, ToolAdapterOutcome)


@dataclass(frozen=True, slots=True)
class ToolEffectPolicy:
    """Adapter-owned declaration of success commit semantics and replay safety."""

    adapter_id: str
    capability_id: str
    success_effect_state: EffectState
    replay_safe_on_not_started: bool

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.adapter_id, field_name="tool adapter_id")
        validate_canonical_identifier(self.capability_id, field_name="tool capability_id")
        if self.success_effect_state not in {"not_started", "committed"}:
            raise ValueError("tool success effect state must be not_started or committed")
        if self.replay_safe_on_not_started != (self.success_effect_state == "not_started"):
            raise ValueError("tool replay safety must match the success effect state")

    @classmethod
    def read_only(cls, *, adapter_id: str, capability_id: str) -> ToolEffectPolicy:
        """Declare a side-effect-free operation eligible for a controlled replay."""
        return cls(
            adapter_id=adapter_id,
            capability_id=capability_id,
            success_effect_state="not_started",
            replay_safe_on_not_started=True,
        )

    @classmethod
    def unknown(cls, *, adapter_id: str, capability_id: str) -> ToolEffectPolicy:
        """Conservatively declare an adapter whose external commit is not replay-safe."""
        return cls(
            adapter_id=adapter_id,
            capability_id=capability_id,
            success_effect_state="committed",
            replay_safe_on_not_started=False,
        )


@dataclass(frozen=True, slots=True)
class ToolInvocationOutcome(Generic[T]):
    """Gateway result paired with the closed receipt that describes its effect."""

    result: T
    receipt: ToolEffectReceipt


def _digest_result(value: object) -> str:
    """Hash a JSON result or its type marker without retaining the underlying value."""
    if is_json_value(value):
        material = json_dumps(value, sort_keys=True, ensure_ascii=False)
    else:
        value_type = type(value)
        material = f"{value_type.__module__}.{value_type.__qualname__}"
    return sha256(material.encode("utf-8")).hexdigest()


def _digest_failure(error: BaseException) -> str:
    """Hash only the exception type, never its potentially sensitive message."""
    error_type = type(error)
    material = f"{error_type.__module__}.{error_type.__qualname__}"
    return sha256(material.encode("utf-8")).hexdigest()


async def _record_failed_tool_occurrence(
    *,
    recorder: RunRecorder | None,
    identity: ExecutionIdentity | None,
    attempt_id: UUID,
    tool_name: str,
    error: BaseException,
) -> None:
    """Report exactly one failed attempt when trusted UDB authority is available."""
    if recorder is None or identity is None:
        return
    fault_ref = await report_tool_invocation_failure_evidence(
        identity=identity,
        attempt_id=attempt_id,
        tool_name=tool_name,
        fault_class=classify_exception(error),
        secured_attempt_id=get_active_secured_node_attempt(),
    )
    if fault_ref is not None:
        recorder.record_fault(fault_ref=fault_ref)


class ToolInvocationGateway:
    """Record one closed receipt around an adapter invocation and preserve failures."""

    async def invoke(
        self,
        *,
        tool_name: str,
        policy: ToolEffectPolicy,
        operation: Callable[[], Awaitable[T | ToolAdapterOutcome[T]]],
        operation_id: UUID | None = None,
        idempotency_key: UUID | None = None,
        callback_managed: bool = False,
    ) -> ToolInvocationOutcome[T]:
        """Run an adapter once; completed/unknown effects are never retried here."""
        recorder = get_active_run_recorder()
        identity = get_active_runtime_evidence_identity()
        if recorder is not None and identity is None:
            raise RuntimeError("Tool Gateway requires runtime identity with an active recorder")
        attempt_id = operation_id or uuid4()
        stable_idempotency_key = idempotency_key or attempt_id
        started_at = perf_counter()
        if recorder is not None:
            # Reserve before calling an adapter: a committed external effect must
            # always have room for its terminal receipt in the bounded Trace.
            recorder.reserve_tool_receipt(operation_id=attempt_id)
            if not callback_managed:
                recorder.record_tool_start(attempt_id, tool_name=tool_name)
        try:
            result = await operation()
            if _is_adapter_outcome(result) and (
                result.operation_id != attempt_id
                or result.idempotency_key != stable_idempotency_key
            ):
                raise ValueError("tool adapter outcome identity mismatch")
        except asyncio.CancelledError as error:
            receipt = ToolEffectReceipt(
                receipt_id=uuid4(),
                operation_id=attempt_id,
                idempotency_key=stable_idempotency_key,
                effect_state="unknown",
                replay_safe=False,
                adapter_id=policy.adapter_id,
                capability_id=policy.capability_id,
                effect_or_result_hash=_digest_failure(error),
            )
            if recorder is not None:
                recorder.record_tool_receipt(receipt)
                if not callback_managed:
                    recorder.record_tool_end(
                        attempt_id,
                        status="cancelled",
                        duration_ms=int((perf_counter() - started_at) * 1000),
                    )
            raise
        except ToolAdapterTerminalError as error:
            evidence = error.evidence
            if (
                evidence.operation_id != attempt_id
                or evidence.idempotency_key != stable_idempotency_key
            ):
                if recorder is not None:
                    recorder.release_tool_receipt_reservation(operation_id=attempt_id)
                raise RuntimeError("tool adapter terminal receipt identity mismatch") from error
            receipt = ToolEffectReceipt(
                receipt_id=evidence.receipt_id,
                operation_id=evidence.operation_id,
                idempotency_key=evidence.idempotency_key,
                effect_state=evidence.effect_state,
                replay_safe=evidence.replay_safe,
                adapter_id=policy.adapter_id,
                capability_id=policy.capability_id,
                effect_or_result_hash=evidence.effect_or_result_hash,
            )
            if recorder is not None:
                recorder.record_tool_receipt(receipt)
                if not callback_managed:
                    recorder.record_tool_end(
                        attempt_id,
                        status="failed",
                        duration_ms=int((perf_counter() - started_at) * 1000),
                    )
            await _record_failed_tool_occurrence(
                recorder=recorder,
                identity=identity,
                attempt_id=attempt_id,
                tool_name=tool_name,
                error=error,
            )
            raise
        except BaseException as error:
            receipt = ToolEffectReceipt(
                receipt_id=uuid4(),
                operation_id=attempt_id,
                idempotency_key=stable_idempotency_key,
                effect_state="unknown",
                replay_safe=False,
                adapter_id=policy.adapter_id,
                capability_id=policy.capability_id,
                effect_or_result_hash=_digest_failure(error),
            )
            if recorder is not None:
                recorder.record_tool_receipt(receipt)
                if not callback_managed:
                    recorder.record_tool_end(
                        attempt_id,
                        status="failed",
                        duration_ms=int((perf_counter() - started_at) * 1000),
                    )
            await _record_failed_tool_occurrence(
                recorder=recorder,
                identity=identity,
                attempt_id=attempt_id,
                tool_name=tool_name,
                error=error,
            )
            raise
        if _is_adapter_outcome(result):
            adapter_outcome: ToolAdapterOutcome[T] | None = result
            final_result: T = result.result
        elif _is_plain_outcome(result):
            adapter_outcome = None
            final_result = result
        else:
            raise TypeError("unsupported tool adapter outcome")
        receipt = ToolEffectReceipt(
            receipt_id=adapter_outcome.receipt_id if adapter_outcome else uuid4(),
            operation_id=adapter_outcome.operation_id if adapter_outcome else attempt_id,
            idempotency_key=(
                adapter_outcome.idempotency_key if adapter_outcome else stable_idempotency_key
            ),
            effect_state=(
                adapter_outcome.effect_state if adapter_outcome else policy.success_effect_state
            ),
            replay_safe=(
                adapter_outcome.replay_safe
                if adapter_outcome
                else policy.replay_safe_on_not_started
                and policy.success_effect_state == "not_started"
            ),
            adapter_id=policy.adapter_id,
            capability_id=policy.capability_id,
            effect_or_result_hash=(
                adapter_outcome.effect_or_result_hash
                if adapter_outcome
                else _digest_result(final_result)
            ),
        )
        if recorder is not None:
            recorder.record_tool_receipt(receipt)
            if not callback_managed:
                recorder.record_tool_end(
                    attempt_id,
                    status="succeeded",
                    duration_ms=int((perf_counter() - started_at) * 1000),
                )
        return ToolInvocationOutcome(result=final_result, receipt=receipt)


__all__ = ["ToolEffectPolicy", "ToolInvocationGateway", "ToolInvocationOutcome"]
