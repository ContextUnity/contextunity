"""Closed Tool Gateway effect-receipt contracts.

Receipts contain identifiers and digests only.  They deliberately exclude tool
arguments, returned content, exception messages, credentials, and provider
metadata that could carry tenant payloads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar
from uuid import UUID

from contextunity.router.modules.observability.evidence_validation import (
    validate_canonical_identifier,
    validate_evidence_hash,
    validate_uuid,
)

EffectState = Literal["not_started", "committed", "unknown", "compensated"]
T = TypeVar("T")


def _validate_adapter_evidence(
    *,
    receipt_id: UUID,
    operation_id: UUID,
    idempotency_key: UUID,
    effect_state: EffectState,
    replay_safe: bool,
    effect_or_result_hash: str,
) -> None:
    validate_uuid(receipt_id, field_name="tool receipt_id")
    validate_uuid(operation_id, field_name="tool operation_id")
    validate_uuid(idempotency_key, field_name="tool idempotency_key")
    if effect_state not in {"not_started", "committed", "unknown", "compensated"}:
        raise ValueError("unsupported tool effect state")
    if replay_safe and effect_state != "not_started":
        raise ValueError("only not_started effects may be replay-safe")
    validate_evidence_hash(effect_or_result_hash)


@dataclass(frozen=True, slots=True)
class ToolAdapterOutcome(Generic[T]):
    """Adapter result paired with adapter-authoritative effect evidence."""

    result: T
    receipt_id: UUID
    operation_id: UUID
    idempotency_key: UUID
    effect_state: EffectState
    replay_safe: bool
    effect_or_result_hash: str

    def __post_init__(self) -> None:
        _validate_adapter_evidence(
            receipt_id=self.receipt_id,
            operation_id=self.operation_id,
            idempotency_key=self.idempotency_key,
            effect_state=self.effect_state,
            replay_safe=self.replay_safe,
            effect_or_result_hash=self.effect_or_result_hash,
        )


@dataclass(frozen=True, slots=True)
class ToolAdapterTerminalEvidence:
    """Adapter-authoritative terminal evidence when no normal result exists."""

    receipt_id: UUID
    operation_id: UUID
    idempotency_key: UUID
    effect_state: EffectState
    replay_safe: bool
    effect_or_result_hash: str

    def __post_init__(self) -> None:
        _validate_adapter_evidence(
            receipt_id=self.receipt_id,
            operation_id=self.operation_id,
            idempotency_key=self.idempotency_key,
            effect_state=self.effect_state,
            replay_safe=self.replay_safe,
            effect_or_result_hash=self.effect_or_result_hash,
        )


class ToolAdapterTerminalError(RuntimeError):
    """Terminate a tool call while preserving its adapter-issued receipt."""

    def __init__(self, evidence: ToolAdapterTerminalEvidence) -> None:
        super().__init__("tool adapter returned a terminal non-result receipt")
        self.evidence = evidence


@dataclass(frozen=True, slots=True)
class ToolEffectReceipt:
    """Adapter-declared commit evidence for exactly one tool invocation."""

    receipt_id: UUID
    operation_id: UUID
    idempotency_key: UUID
    effect_state: EffectState
    replay_safe: bool
    adapter_id: str
    capability_id: str
    effect_or_result_hash: str

    def __post_init__(self) -> None:
        _validate_adapter_evidence(
            receipt_id=self.receipt_id,
            operation_id=self.operation_id,
            idempotency_key=self.idempotency_key,
            effect_state=self.effect_state,
            replay_safe=self.replay_safe,
            effect_or_result_hash=self.effect_or_result_hash,
        )
        validate_canonical_identifier(self.adapter_id, field_name="tool adapter_id")
        validate_canonical_identifier(self.capability_id, field_name="tool capability_id")


__all__ = [
    "EffectState",
    "ToolAdapterOutcome",
    "ToolAdapterTerminalError",
    "ToolAdapterTerminalEvidence",
    "ToolEffectReceipt",
]
