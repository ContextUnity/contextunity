"""Canonical BrainSynapse row contract and Q-update decision shared by both backends."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence, Set
from datetime import datetime
from enum import Enum
from typing import Annotated, ClassVar, NamedTuple, NoReturn
from uuid import UUID

from contextunity.core.types import JsonDict, is_json_dict, is_object_list
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, model_validator

from contextunity.brain.core.exceptions import BrainValidationError, SynapseDataContractError
from contextunity.brain.reward_constants import clamp_q
from contextunity.brain.reward_policy import PROCESSED_REWARD_EVENTS_KEY

SYNAPSE_QUERY_FIELDS: tuple[str, ...] = (
    "id",
    "agent_id",
    "graph_name",
    "graph_run_id",
    "node_id",
    "node_name",
    "action_type",
    "action_data",
    "action_data_ref",
    "context_summary",
    "thought_trace_ref",
    "content_hash",
    "client_id",
    "node_role",
    "fault_class",
    "status",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "scope_path",
    "metadata",
    "created_at",
    "updated_at",
)
SYNAPSE_RECORD_FIELDS: tuple[str, ...] = (
    "id",
    "agent_id",
    "action_type",
    "node_role",
    "status",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "scope_path",
    "metadata",
    "created_at",
    "updated_at",
)
SYNAPSE_UPDATE_FIELDS: tuple[str, ...] = (
    "id",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "updated_at",
)
SYNAPSE_LOCK_FIELDS: tuple[str, ...] = (*SYNAPSE_UPDATE_FIELDS, "fault_class", "status")


class SynapseQIdempotencyLedger(str, Enum):
    """Storage-owned metadata list that records the applied keys of one operation."""

    REWARD = PROCESSED_REWARD_EVENTS_KEY
    AGING = "processed_aging_windows"


def strip_synapse_ledgers(
    metadata: JsonDict | None, *ledgers: SynapseQIdempotencyLedger
) -> JsonDict:
    """Return caller metadata without the named ledgers, which only storage may write."""
    return {name: value for name, value in (metadata or {}).items() if name not in ledgers}


def _reject(message: str) -> NoReturn:
    raise SynapseDataContractError(f"Persisted BrainSynapse {message}")


def _require_keys(row: Mapping[str, object], fields: Sequence[str]) -> None:
    if set(row) != set(fields):
        _reject("row has an invalid key set")


def _require_uuid(row: Mapping[str, object], field_name: str) -> str:
    value = row[field_name]
    if not isinstance(value, str):
        _reject(f"{field_name} must be a UUID string")
    try:
        _ = UUID(value)
    except ValueError as exc:
        raise SynapseDataContractError(
            f"Persisted BrainSynapse {field_name} must be a UUID string"
        ) from exc
    return value


def _require_str(row: Mapping[str, object], field_name: str) -> str:
    value = row[field_name]
    if not isinstance(value, str):
        _reject(f"{field_name} must be a string")
    return value


def _require_optional_str(row: Mapping[str, object], field_name: str) -> str | None:
    value = row[field_name]
    if value is not None and not isinstance(value, str):
        _reject(f"{field_name} must be a string or null")
    return value


def _require_json_object(row: Mapping[str, object], field_name: str) -> JsonDict:
    value = row[field_name]
    if not is_json_dict(value):
        _reject(f"{field_name} must be a JSON object")
    return value


def require_finite_q(value: object, field_name: str) -> float:
    """Return one persisted Q-value or reject a non-finite durable cell."""
    if isinstance(value, bool) or not isinstance(value, float):
        _reject(f"{field_name} must be a finite Q-value")
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        _reject(f"{field_name} must be a finite Q-value")
    return value


def require_persisted_q_triplet(
    q_action: object, q_hypothesis: object, q_relevance: object
) -> dict[str, float]:
    """Return the three persisted Q inputs or reject a malformed durable row."""
    return {
        "q_action": require_finite_q(q_action, "q_action"),
        "q_hypothesis": require_finite_q(q_hypothesis, "q_hypothesis"),
        "q_relevance": require_finite_q(q_relevance, "q_relevance"),
    }


def _require_q(row: Mapping[str, object], field_name: str) -> float:
    return require_finite_q(row[field_name], field_name)


def parse_synapse_timestamp(value: object, field_name: str = "updated_at") -> datetime:
    """Return one persisted instant or reject text without a UTC offset."""
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    except ValueError as exc:
        raise SynapseDataContractError(
            f"Persisted BrainSynapse {field_name} must be an offset timestamp"
        ) from exc
    if not isinstance(parsed, datetime) or parsed.utcoffset() is None:
        _reject(f"{field_name} must be an offset timestamp")
    return parsed


def _require_timestamp(row: Mapping[str, object], field_name: str) -> str:
    value = _require_str(row, field_name)
    _ = parse_synapse_timestamp(value, field_name)
    return value


def _validated_q_fields(row: Mapping[str, object]) -> JsonDict:
    return {
        "q_action": _require_q(row, "q_action"),
        "q_hypothesis": _require_q(row, "q_hypothesis"),
        "q_relevance": _require_q(row, "q_relevance"),
        "q_composite": _require_q(row, "q_composite"),
    }


def validate_synapse_query_row(row: Mapping[str, object]) -> JsonDict:
    """Return one closed public row or reject a malformed durable projection."""
    _require_keys(row, SYNAPSE_QUERY_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        "agent_id": _require_str(row, "agent_id"),
        "graph_name": _require_optional_str(row, "graph_name"),
        "graph_run_id": _require_optional_str(row, "graph_run_id"),
        "node_id": _require_optional_str(row, "node_id"),
        "node_name": _require_optional_str(row, "node_name"),
        "action_type": _require_str(row, "action_type"),
        "action_data": _require_json_object(row, "action_data"),
        "action_data_ref": _require_optional_str(row, "action_data_ref"),
        "context_summary": _require_optional_str(row, "context_summary"),
        "thought_trace_ref": _require_optional_str(row, "thought_trace_ref"),
        "content_hash": _require_optional_str(row, "content_hash"),
        "client_id": _require_optional_str(row, "client_id"),
        "node_role": _require_str(row, "node_role"),
        "fault_class": _require_optional_str(row, "fault_class"),
        "status": _require_str(row, "status"),
        **_validated_q_fields(row),
        "scope_path": _require_optional_str(row, "scope_path"),
        "metadata": _require_json_object(row, "metadata"),
        "created_at": _require_timestamp(row, "created_at"),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


def validate_synapse_record_result(row: Mapping[str, object]) -> JsonDict:
    """Return the closed RecordSynapse receipt or reject malformed durable output."""
    _require_keys(row, SYNAPSE_RECORD_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        "agent_id": _require_str(row, "agent_id"),
        "action_type": _require_str(row, "action_type"),
        "node_role": _require_str(row, "node_role"),
        "status": _require_str(row, "status"),
        **_validated_q_fields(row),
        "scope_path": _require_optional_str(row, "scope_path"),
        "metadata": _require_json_object(row, "metadata"),
        "created_at": _require_timestamp(row, "created_at"),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


def validate_synapse_update_result(row: Mapping[str, object]) -> JsonDict:
    """Return the closed UpdateSynapseQ receipt or reject malformed durable output."""
    _require_keys(row, SYNAPSE_UPDATE_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        **_validated_q_fields(row),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


def validate_synapse_lock_row(row: Mapping[str, object]) -> dict[str, object]:
    """Validate only what an update decides on; an absent ledger reads as empty."""
    flags = {ledger.value: f"has_{ledger.value}" for ledger in SynapseQIdempotencyLedger}
    _require_keys(row, (*SYNAPSE_LOCK_FIELDS, "metadata_type", *flags, *flags.values()))
    if row["metadata_type"] != "object":
        _reject("metadata must be a JSON object")
    return {
        **validate_synapse_update_result({name: row[name] for name in SYNAPSE_UPDATE_FIELDS}),
        "fault_class": _require_optional_str(row, "fault_class"),
        "status": _require_str(row, "status"),
        **{name: row[name] if row[flag] else [] for name, flag in flags.items()},
    }


class SynapseQUpdateDisposition(str, Enum):
    """What the locked write did with one command."""

    APPLIED = "applied"
    REPLAYED = "replayed"
    CONFLICT = "conflict"
    MISSING = "missing"
    UNREADABLE = "unreadable"


class FrozenSynapseModel(BaseModel):
    """Closed immutable base for Synapse update and aging records."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)


class SynapseQUpdateFence(FrozenSynapseModel):
    """Snapshot that the locked row must still equal for a command to apply."""

    expected_updated_at: Annotated[datetime, BeforeValidator(parse_synapse_timestamp)]
    expected_q_action: float
    expected_q_hypothesis: float
    expected_q_relevance: float
    expected_status: str
    expected_fault_class: str | None

    @classmethod
    def from_row(cls, row: Mapping[str, object]) -> SynapseQUpdateFence:
        """Project the fenced fields of one validated row."""
        return cls.model_validate(
            {name: row[name.removeprefix("expected_")] for name in cls.model_fields}
        )


type ClampedQ = Annotated[float, AfterValidator(clamp_q)]


class SynapseQChange(FrozenSynapseModel):
    """Field changes for one Synapse; ``None`` stays unchanged, Q-values clamp to 0..1."""

    synapse_id: str
    q_action: ClampedQ | None = None
    q_hypothesis: ClampedQ | None = None
    q_relevance: ClampedQ | None = None
    fault_class: str | None = None
    status: str | None = None
    metadata_patch: JsonDict | None = None
    idempotency_key: str | None = None
    idempotency_ledger: SynapseQIdempotencyLedger = SynapseQIdempotencyLedger.REWARD

    @model_validator(mode="after")
    def _require_key_for_aging(self) -> SynapseQChange:
        aging = self.idempotency_ledger is SynapseQIdempotencyLedger.AGING
        if aging and self.idempotency_key is None:
            raise ValueError("an aging update requires an idempotency_key")
        return self


class SynapseQUpdateCommand(SynapseQChange):
    """One requested Synapse update and the snapshot it depends on."""

    fence: SynapseQUpdateFence | None = None


class SynapseQWriteIntent(SynapseQChange):
    """Accepted changes for a locked row, with the ledger a keyed write leaves."""

    next_ledger: list[str] | None = None


class SynapseQUpdateReceipt(FrozenSynapseModel):
    """Authoritative disposition and the stored row, ``None`` when missing or held by a peer."""

    synapse_id: str
    disposition: SynapseQUpdateDisposition
    row: JsonDict | None


class SynapseQUpdatePlan(NamedTuple):
    """Decision for one command, its locked row and, when applied, what to write."""

    synapse_id: str
    disposition: SynapseQUpdateDisposition
    row: dict[str, object] | None = None
    intent: SynapseQWriteIntent | None = None


def _ledger_events(value: object) -> list[str] | None:
    if is_object_list(value):
        events = [event for event in value if isinstance(event, str)]
        if len(events) == len(value):
            return events
    return None


def read_synapse_ledger(row: JsonDict, ledger: SynapseQIdempotencyLedger) -> list[str] | None:
    """Return the applied keys: empty when absent, ``None`` unless a list of strings."""
    return _ledger_events(_require_json_object(row, "metadata").get(ledger.value, []))


def prepare_synapse_q_update(
    synapse_id: str, command: SynapseQUpdateCommand, row: dict[str, object] | None
) -> SynapseQUpdatePlan:
    """Decide one command: missing, unreadable, replayed, conflict, applied.

    An unreadable aging ledger skips only its own row; the rest of the batch proceeds.

    Raises:
        SynapseDataContractError: the reward ledger is not a list of strings.
    """
    if row is None:
        return SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.MISSING)
    key = command.idempotency_key
    next_ledger: list[str] | None = None
    if key is not None:
        ledger = command.idempotency_ledger
        events = _ledger_events(row[ledger.value])
        if events is None:
            if ledger is not SynapseQIdempotencyLedger.AGING:
                _reject(f"metadata.{ledger.value} must be a list of strings")
            return SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.UNREADABLE, row)
        if key in events:
            return SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.REPLAYED, row)
        next_ledger = [*events, key]
    if command.fence is not None and command.fence != SynapseQUpdateFence.from_row(row):
        return SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.CONFLICT, row)

    # A caller's patch can neither erase nor forge a ledger.
    patch = strip_synapse_ledgers(command.metadata_patch, *SynapseQIdempotencyLedger)
    intent = SynapseQWriteIntent.model_validate(
        {
            **command.model_dump(exclude={"fence"}),
            "synapse_id": synapse_id,
            "metadata_patch": patch or None,
            "next_ledger": next_ledger,
        }
    )
    return SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.APPLIED, row, intent)


def require_unique_synapse_ids(ids: Sequence[str]) -> list[str]:
    """Return the batch ids as the backend stores them, rejecting a repeated Synapse."""
    if len(set(ids)) != len(ids):
        raise BrainValidationError(message="A Synapse Q-update batch must not repeat a synapse_id")
    return list(ids)


def plan_synapse_q_updates(
    ids: Sequence[str],
    updates: Sequence[SynapseQUpdateCommand],
    rows: Iterable[Mapping[str, object]],
    *,
    skipped: Set[str] = frozenset(),
) -> list[SynapseQUpdatePlan]:
    """Validate the locked rows, then decide every command in order.

    An id in ``skipped`` without a locked row exists but is held by a peer: ``CONFLICT``.
    """
    locked = {row["id"]: row for row in map(validate_synapse_lock_row, rows)}
    return [
        SynapseQUpdatePlan(synapse_id, SynapseQUpdateDisposition.CONFLICT)
        if synapse_id in skipped and synapse_id not in locked
        else prepare_synapse_q_update(synapse_id, command, locked.get(synapse_id))
        for synapse_id, command in zip(ids, updates, strict=True)
    ]


def synapse_q_update_receipts(
    plans: Sequence[SynapseQUpdatePlan], written: Iterable[Mapping[str, object]]
) -> list[SynapseQUpdateReceipt]:
    """Build receipts in command order, rejecting an applied row storage did not return."""
    stored = {row["id"]: row for row in written}
    receipts: list[SynapseQUpdateReceipt] = []
    for synapse_id, disposition, locked, intent in plans:
        source = locked if intent is None else stored.get(synapse_id)
        row: JsonDict | None = None
        if source is not None:
            row = validate_synapse_update_result(
                {name: source[name] for name in SYNAPSE_UPDATE_FIELDS}
            )
        elif intent is not None:
            _reject("update returned no row")
        receipts.append(
            SynapseQUpdateReceipt(synapse_id=synapse_id, disposition=disposition, row=row)
        )
    return receipts


__all__ = (
    "FrozenSynapseModel",
    "SYNAPSE_LOCK_FIELDS",
    "SYNAPSE_QUERY_FIELDS",
    "SYNAPSE_RECORD_FIELDS",
    "SYNAPSE_UPDATE_FIELDS",
    "SynapseQIdempotencyLedger",
    "SynapseQUpdateCommand",
    "SynapseQUpdateDisposition",
    "SynapseQUpdateFence",
    "SynapseQUpdateReceipt",
    "parse_synapse_timestamp",
    "plan_synapse_q_updates",
    "read_synapse_ledger",
    "require_finite_q",
    "require_persisted_q_triplet",
    "require_unique_synapse_ids",
    "strip_synapse_ledgers",
    "synapse_q_update_receipts",
    "validate_synapse_query_row",
    "validate_synapse_record_result",
    "validate_synapse_update_result",
)
