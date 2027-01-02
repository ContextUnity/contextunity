"""Q-value aging policy for BrainSynapse.

Stale learning signals decay toward a neutral target. This module decides, as a
pure function of one persisted row and an explicit UTC timestamp, whether a
Synapse ages and which Q inputs it receives. ``SynapseHandlersMixin`` performs
the reads and writes; storage derives ``q_composite`` from the three inputs.

Until B-002 AC B7 moves reward and aging receipts to one append-only table, aging receipts live
in the reserved key ``metadata.processed_aging_windows``. A list of strings stored there earlier
reads as receipts (``SKIPPED_ALREADY_AGED``); any other decoded value is ``SKIPPED_UNREADABLE``.
Metadata the store cannot decode fails the whole cycle at the read: over 200 levels or ``1e400``
on SQLite, several hundred levels or an integer over 4300 digits on PostgreSQL.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import Enum

from contextunity.core.faults import AGENT_FAULT
from contextunity.core.narrowing import as_str
from contextunity.core.tenant_policy import is_concrete_tenant_id, is_project_tenant
from contextunity.core.types import JsonDict

from .core.config.main import SynapsesConfig
from .core.exceptions import BrainValidationError
from .reward_constants import clamp_q
from .reward_policy import is_trainable_tenant
from .storage.synapse_row_contract import (
    FrozenSynapseModel,
    SynapseQIdempotencyLedger,
    SynapseQUpdateDisposition,
    SynapseQUpdateReceipt,
    parse_synapse_timestamp,
    read_synapse_ledger,
    require_finite_q,
    require_persisted_q_triplet,
)

_AGING_STATUSES = frozenset({"active", "confirmed"})
_UTC_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class SynapseAgingOutcome(str, Enum):
    """Closed result of one candidate; ``ELIGIBLE`` is the pre-write verdict."""

    ELIGIBLE = "eligible"
    APPLIED = "applied"
    SKIPPED_EXCLUDED_TENANT = "skipped_excluded_tenant"
    SKIPPED_EXCLUDED_FAULT = "skipped_excluded_fault"
    SKIPPED_INACTIVE_STATUS = "skipped_inactive_status"
    SKIPPED_NOT_STALE = "skipped_not_stale"
    SKIPPED_ALREADY_AGED = "skipped_already_aged"
    SKIPPED_UNCHANGED = "skipped_unchanged"
    SKIPPED_MISSING = "skipped_missing"
    SKIPPED_CONFLICT = "skipped_conflict"
    SKIPPED_UNREADABLE = "skipped_unreadable"


class SynapseAgingPolicy(FrozenSynapseModel):
    """Aging parameters projected from the validated ``synapses`` config."""

    stale_after_seconds: int
    decay_factor: float
    neutral_q: float
    idempotency_window_seconds: int
    max_candidates_per_cycle: int

    @classmethod
    def from_config(cls, config: SynapsesConfig) -> SynapseAgingPolicy:
        """Project the aging fields of a validated ``SynapsesConfig``."""
        return cls(
            stale_after_seconds=config.aging_stale_after_seconds,
            decay_factor=config.aging_decay_factor,
            neutral_q=config.aging_neutral_q,
            idempotency_window_seconds=config.aging_idempotency_window_seconds,
            max_candidates_per_cycle=config.aging_max_candidates_per_cycle,
        )


class SynapseQTriplet(FrozenSynapseModel):
    """The three writable Q inputs."""

    q_action: float
    q_hypothesis: float
    q_relevance: float


class SynapseAgingDecision(FrozenSynapseModel):
    """Outcome of one candidate in one aging window.

    ``q_after`` holds the proposed inputs while ``ELIGIBLE`` and the stored
    inputs once ``APPLIED``. ``q_composite_after`` is the value storage derived.
    """

    synapse_id: str
    window_key: str
    outcome: SynapseAgingOutcome
    reason: str
    q_before: SynapseQTriplet
    q_composite_before: float
    q_after: SynapseQTriplet | None = None
    q_composite_after: float | None = None


class SynapseAgingCycleResult(FrozenSynapseModel):
    """One tenant cycle; a disabled cycle carries no window and no decisions."""

    tenant_id: str
    enabled: bool
    window_key: str | None = None
    decisions: tuple[SynapseAgingDecision, ...] = ()


def compute_aging_window_key(now: datetime, window_seconds: int) -> str:
    """Return the idempotency key of the fixed UTC window containing ``now``.

    Raises:
        BrainValidationError: ``now`` has no UTC offset or ``window_seconds`` is below 1.
    """
    if now.utcoffset() is None:
        raise BrainValidationError(message="Synapse aging requires a timezone-aware timestamp")
    if window_seconds < 1:
        raise BrainValidationError(message="Synapse aging window must be at least 1 second")
    elapsed = now - _UTC_EPOCH
    start = (elapsed.days * 86_400 + elapsed.seconds) // window_seconds * window_seconds
    return f"synapse-aging:{window_seconds}:{start}"


def _decay(value: float, policy: SynapseAgingPolicy) -> float:
    return clamp_q(policy.neutral_q + (value - policy.neutral_q) * policy.decay_factor)


def evaluate_aging_candidate(
    row: JsonDict, *, tenant_id: str, policy: SynapseAgingPolicy, now: datetime
) -> SynapseAgingDecision:
    """Decide whether one validated Synapse row ages at ``now``.

    Returns:
        An ``ELIGIBLE`` decision with the decayed inputs, or the first matching
        skip: tenant, fault, status, unreadable ledger, window replay, staleness, unchanged.

    Raises:
        SynapseDataContractError: a persisted Q-value or timestamp is malformed.
    """
    window_key = compute_aging_window_key(now, policy.idempotency_window_seconds)
    before = SynapseQTriplet.model_validate(
        require_persisted_q_triplet(row["q_action"], row["q_hypothesis"], row["q_relevance"])
    )
    after = SynapseQTriplet(
        q_action=_decay(before.q_action, policy),
        q_hypothesis=_decay(before.q_hypothesis, policy),
        q_relevance=_decay(before.q_relevance, policy),
    )
    age = now - parse_synapse_timestamp(row["updated_at"])

    outcome, reason = SynapseAgingOutcome.ELIGIBLE, f"stale for {age}"
    if not (
        is_concrete_tenant_id(tenant_id)
        and is_project_tenant(tenant_id)
        and is_trainable_tenant(tenant_id)
    ):
        outcome, reason = SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT, "tenant is not trainable"
    elif row["fault_class"] not in (None, AGENT_FAULT):
        outcome = SynapseAgingOutcome.SKIPPED_EXCLUDED_FAULT
        reason = f"fault is {row['fault_class']}"
    elif row["status"] not in _AGING_STATUSES:
        outcome, reason = SynapseAgingOutcome.SKIPPED_INACTIVE_STATUS, f"status is {row['status']}"
    elif (windows := read_synapse_ledger(row, SynapseQIdempotencyLedger.AGING)) is None:
        outcome = SynapseAgingOutcome.SKIPPED_UNREADABLE
        reason = "aging ledger is not a list of strings"
    elif window_key in windows:
        outcome, reason = SynapseAgingOutcome.SKIPPED_ALREADY_AGED, "window already applied"
    elif age < timedelta(seconds=policy.stale_after_seconds):
        outcome, reason = SynapseAgingOutcome.SKIPPED_NOT_STALE, f"updated {age} ago"
    elif after == before:
        outcome, reason = (
            SynapseAgingOutcome.SKIPPED_UNCHANGED,
            "Q inputs are at the neutral target",
        )

    return SynapseAgingDecision(
        synapse_id=as_str(row["id"]),
        window_key=window_key,
        outcome=outcome,
        reason=reason,
        q_before=before,
        q_composite_before=require_finite_q(row["q_composite"], "q_composite"),
        q_after=after if outcome is SynapseAgingOutcome.ELIGIBLE else None,
    )


_SETTLED_OUTCOMES = {
    SynapseQUpdateDisposition.APPLIED: SynapseAgingOutcome.APPLIED,
    SynapseQUpdateDisposition.REPLAYED: SynapseAgingOutcome.SKIPPED_ALREADY_AGED,
    SynapseQUpdateDisposition.CONFLICT: SynapseAgingOutcome.SKIPPED_CONFLICT,
    SynapseQUpdateDisposition.MISSING: SynapseAgingOutcome.SKIPPED_MISSING,
    SynapseQUpdateDisposition.UNREADABLE: SynapseAgingOutcome.SKIPPED_UNREADABLE,
}


def settle_aging_decision(
    decision: SynapseAgingDecision, receipt: SynapseQUpdateReceipt
) -> SynapseAgingDecision:
    """Replace an ``ELIGIBLE`` verdict with what storage reports it did."""
    outcome = _SETTLED_OUTCOMES[receipt.disposition]
    if receipt.row is None or outcome is not SynapseAgingOutcome.APPLIED:
        reason = f"locked write reported {receipt.disposition.value}"
        return decision.model_copy(update={"outcome": outcome, "reason": reason, "q_after": None})
    stored = {name: receipt.row[name] for name in SynapseQTriplet.model_fields}
    return decision.model_copy(
        update={
            "outcome": outcome,
            "q_after": SynapseQTriplet.model_validate(stored),
            "q_composite_after": receipt.row["q_composite"],
        }
    )


__all__ = [
    "SynapseAgingCycleResult",
    "SynapseAgingDecision",
    "SynapseAgingOutcome",
    "SynapseAgingPolicy",
    "SynapseQTriplet",
    "compute_aging_window_key",
    "evaluate_aging_candidate",
    "settle_aging_decision",
]
