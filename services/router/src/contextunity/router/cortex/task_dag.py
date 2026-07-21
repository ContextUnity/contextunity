"""Closed Router-owned Task-DAG contribution and fan-in contracts.

The module deliberately owns only in-run coordination metadata.  Payload bytes
stay in the existing tenant-scoped Blackboard PassByRef store; completed traces
receive the resulting bounded refs through the shared RunRecorder.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core.types import ContextUnitPayload, is_object_dict, is_object_list

from contextunity.router.modules.observability.evidence_validation import (
    MAX_EVIDENCE_REFS,
    validate_canonical_identifier,
    validate_uuid,
)
from contextunity.router.modules.observability.run_evidence import (
    ContributionRef,
    EvidenceHash,
    FanInRef,
)


class TaskDagLifecycleError(ValueError):
    """Reject malformed or conflicting live Task-DAG coordination evidence."""


DAG_CONTRIBUTION_STATE_KEY = "__dag_contribution"
"""Internal branch-state key emitted only by the guarded fan-out resolver."""


def _require_evidence_hash(value: object) -> EvidenceHash:
    if not isinstance(value, EvidenceHash):
        raise TaskDagLifecycleError("contribution content_hash must be an EvidenceHash")
    return value


def _require_contribution_ref(value: object) -> ContributionRef:
    if not isinstance(value, ContributionRef):
        raise TaskDagLifecycleError("contribution_ref must be a ContributionRef")
    return value


def _require_payload_ref(value: object) -> ContributionPayloadRef:
    if not isinstance(value, ContributionPayloadRef):
        raise TaskDagLifecycleError("contribution payload_ref is invalid")
    return value


@dataclass(frozen=True, slots=True)
class FanoutSlot:
    """One compiler-declared source binding and its target node."""

    slot_id: str
    target_node: str

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.slot_id, field_name="fan-out slot_id")
        validate_canonical_identifier(self.target_node, field_name="fan-out target_node")


@dataclass(frozen=True, slots=True)
class FanoutTopology:
    """Closed compiler-owned fan-out routing topology for one condition."""

    group_id: str
    slots: tuple[FanoutSlot, ...]
    schema_version: str = "contextunity.fanout-topology/v1"

    def __post_init__(self) -> None:
        validate_canonical_identifier(self.group_id, field_name="fan-out group_id")
        if self.schema_version != "contextunity.fanout-topology/v1":
            raise TaskDagLifecycleError("unsupported fan-out topology schema version")
        if not self.slots or len(self.slots) > MAX_EVIDENCE_REFS:
            raise TaskDagLifecycleError("fan-out topology has invalid slot count")
        if len({slot.slot_id for slot in self.slots}) != len(self.slots):
            raise TaskDagLifecycleError("fan-out topology slots must be unique")

    def selected_routes(self, selected_slots: tuple[str, ...]) -> tuple[FanoutSlot, ...]:
        """Return an allowed selected subset in declared deterministic slot order."""
        if len(selected_slots) != len(set(selected_slots)):
            raise TaskDagLifecycleError("Task-DAG fan-out selected duplicate source bindings")
        declared = {slot.slot_id for slot in self.slots}
        if any(slot_id not in declared for slot_id in selected_slots):
            raise TaskDagLifecycleError("Task-DAG fan-out source is absent from declared topology")
        selected = set(selected_slots)
        routes = tuple(slot for slot in self.slots if slot.slot_id in selected)
        if not routes:
            raise TaskDagLifecycleError("Task-DAG fan-out has no selected declared slots")
        return routes


@dataclass(frozen=True, slots=True)
class FanoutContributionRequest:
    """Closed internal instruction for a secured branch to publish one contribution."""

    dag_id: str
    group_id: str
    slot_id: str
    expected_slots: tuple[str, ...]
    run_id: UUID
    tenant_id: str
    schema_version: str = "contextunity.fanout-contribution-request/v1"

    def __post_init__(self) -> None:
        for field_name, value in (
            ("dag_id", self.dag_id),
            ("group_id", self.group_id),
            ("slot_id", self.slot_id),
            ("tenant_id", self.tenant_id),
        ):
            validate_canonical_identifier(value, field_name=field_name)
        validate_uuid(self.run_id, field_name="fanout run_id")
        if self.schema_version != "contextunity.fanout-contribution-request/v1":
            raise TaskDagLifecycleError("unsupported fan-out contribution request schema version")
        if not self.expected_slots or len(self.expected_slots) > MAX_EVIDENCE_REFS:
            raise TaskDagLifecycleError("fan-out contribution request has invalid expected slots")
        if len(self.expected_slots) != len(set(self.expected_slots)):
            raise TaskDagLifecycleError(
                "fan-out contribution request expected slots must be unique"
            )
        if self.slot_id not in self.expected_slots:
            raise TaskDagLifecycleError("fan-out contribution request slot is not expected")
        for expected_slot in self.expected_slots:
            validate_canonical_identifier(expected_slot, field_name="expected contribution slot")

    def as_state_value(self) -> ContextUnitPayload:
        """Serialize the request as a bounded internal graph-state value."""
        return {
            "schema_version": self.schema_version,
            "dag_id": self.dag_id,
            "group_id": self.group_id,
            "slot_id": self.slot_id,
            "expected_slots": list(self.expected_slots),
            "run_id": str(self.run_id),
            "tenant_id": self.tenant_id,
        }


def parse_fanout_contribution_request(raw: object) -> FanoutContributionRequest | None:
    """Parse one internal request or reject a malformed request-shaped state value."""
    if raw is None:
        return None
    if not is_object_dict(raw):
        raise TaskDagLifecycleError("fan-out contribution request must be an object")
    schema_version = raw.get("schema_version")
    dag_id = raw.get("dag_id")
    group_id = raw.get("group_id")
    slot_id = raw.get("slot_id")
    tenant_id = raw.get("tenant_id")
    run_id = raw.get("run_id")
    expected_slots_raw = raw.get("expected_slots")
    if not isinstance(schema_version, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid schema_version")
    if not isinstance(dag_id, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid dag_id")
    if not isinstance(group_id, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid group_id")
    if not isinstance(slot_id, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid slot_id")
    if not isinstance(tenant_id, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid tenant_id")
    if not isinstance(run_id, str):
        raise TaskDagLifecycleError("fan-out contribution request has invalid run_id")
    if not is_object_list(expected_slots_raw):
        raise TaskDagLifecycleError("fan-out contribution request expected slots are invalid")
    expected_slots: list[str] = []
    for expected_slot in expected_slots_raw:
        if not isinstance(expected_slot, str):
            raise TaskDagLifecycleError("fan-out contribution request expected slots are invalid")
        expected_slots.append(expected_slot)
    try:
        parsed_run_id = UUID(run_id)
    except ValueError as exc:
        raise TaskDagLifecycleError("fan-out contribution request run_id is invalid") from exc
    return FanoutContributionRequest(
        schema_version=schema_version,
        dag_id=dag_id,
        group_id=group_id,
        slot_id=slot_id,
        expected_slots=tuple(expected_slots),
        run_id=parsed_run_id,
        tenant_id=tenant_id,
    )


def payload_ref_from_pass_by_ref_envelope(
    envelope: object,
    *,
    tenant_id: str,
) -> ContributionPayloadRef:
    """Narrow an existing Blackboard envelope without copying its payload bytes."""
    if not is_object_dict(envelope) or envelope.get("ref_kind") != "blackboard":
        raise TaskDagLifecycleError("contribution payload must be a Blackboard PassByRef envelope")
    memory_ref = envelope.get("memory_ref")
    content_hash = envelope.get("content_hash")
    origin_tenant_id = envelope.get("origin_tenant_id")
    expires_at_raw = envelope.get("expires_at")
    if not isinstance(memory_ref, str) or not isinstance(content_hash, str):
        raise TaskDagLifecycleError("contribution payload ref is malformed")
    if not isinstance(origin_tenant_id, str) or origin_tenant_id != tenant_id:
        raise TaskDagLifecycleError(
            "contribution payload ref tenant does not match execution tenant"
        )
    if not content_hash.startswith("sha256:"):
        raise TaskDagLifecycleError("contribution payload ref hash is malformed")
    try:
        memory_ref_id = UUID(memory_ref)
        hash_value = EvidenceHash(content_hash.removeprefix("sha256:"))
    except ValueError as exc:
        raise TaskDagLifecycleError("contribution payload ref is malformed") from exc
    expires_at: datetime | None = None
    if expires_at_raw is not None:
        if not isinstance(expires_at_raw, str):
            raise TaskDagLifecycleError("contribution payload ref expiry is malformed")
        try:
            expires_at = datetime.fromisoformat(expires_at_raw)
        except ValueError as exc:
            raise TaskDagLifecycleError("contribution payload ref expiry is malformed") from exc
    return ContributionPayloadRef(
        memory_ref=memory_ref_id,
        content_hash=hash_value,
        origin_tenant_id=origin_tenant_id,
        expires_at=expires_at,
    )


@dataclass(frozen=True, slots=True)
class ContributionPayloadRef:
    """Validated tenant-scoped Blackboard payload reference for one branch."""

    memory_ref: UUID
    content_hash: EvidenceHash
    origin_tenant_id: str
    expires_at: datetime | None

    def __post_init__(self) -> None:
        validate_uuid(self.memory_ref, field_name="contribution memory_ref")
        validate_canonical_identifier(self.origin_tenant_id, field_name="origin_tenant_id")
        _ = _require_evidence_hash(self.content_hash)
        if self.expires_at is not None:
            if self.expires_at.tzinfo is None:
                raise TaskDagLifecycleError(
                    "contribution payload ref expiry must be timezone-aware"
                )
            if self.expires_at <= datetime.now(UTC):
                raise TaskDagLifecycleError("contribution payload ref is expired")


@dataclass(frozen=True, slots=True)
class GraphContribution:
    """One branch's closed, payload-free contribution to a declared fan-in."""

    contribution_ref: ContributionRef
    dag_id: str
    group_id: str
    slot_id: str
    producer_node_id: str
    attempt_id: UUID
    run_id: UUID
    tenant_id: str
    payload_ref: ContributionPayloadRef
    schema_version: str = "contextunity.graph-contribution/v1"

    def __post_init__(self) -> None:
        _ = _require_contribution_ref(self.contribution_ref)
        for field_name, value in (
            ("dag_id", self.dag_id),
            ("group_id", self.group_id),
            ("slot_id", self.slot_id),
            ("producer_node_id", self.producer_node_id),
            ("tenant_id", self.tenant_id),
        ):
            validate_canonical_identifier(value, field_name=field_name)
        if self.schema_version != "contextunity.graph-contribution/v1":
            raise TaskDagLifecycleError("unsupported GraphContribution schema version")
        validate_uuid(self.attempt_id, field_name="contribution attempt_id")
        validate_uuid(self.run_id, field_name="contribution run_id")
        _ = _require_payload_ref(self.payload_ref)
        if self.payload_ref.origin_tenant_id != self.tenant_id:
            raise TaskDagLifecycleError(
                "contribution payload ref tenant does not match contribution"
            )


@dataclass(frozen=True, slots=True)
class CoordinationFrame:
    """Deterministic Router-owned frame for one declared fan-out/fan-in group."""

    dag_id: str
    group_id: str
    run_id: UUID
    tenant_id: str
    expected_slots: tuple[str, ...]
    contributions: tuple[GraphContribution, ...] = ()
    schema_version: str = "contextunity.coordination-frame/v1"

    def __post_init__(self) -> None:
        for field_name, value in (
            ("dag_id", self.dag_id),
            ("group_id", self.group_id),
            ("tenant_id", self.tenant_id),
        ):
            validate_canonical_identifier(value, field_name=field_name)
        validate_uuid(self.run_id, field_name="coordination run_id")
        if self.schema_version != "contextunity.coordination-frame/v1":
            raise TaskDagLifecycleError("unsupported CoordinationFrame schema version")
        if not self.expected_slots:
            raise TaskDagLifecycleError("coordination frame requires expected slots")
        if len(self.expected_slots) > MAX_EVIDENCE_REFS:
            raise TaskDagLifecycleError("coordination frame exceeds contribution slot budget")
        if len(set(self.expected_slots)) != len(self.expected_slots):
            raise TaskDagLifecycleError("coordination frame expected slots must be unique")
        for slot_id in self.expected_slots:
            validate_canonical_identifier(slot_id, field_name="expected contribution slot")
        if len(self.contributions) > len(self.expected_slots):
            raise TaskDagLifecycleError("coordination frame has too many contributions")
        seen_slots: set[str] = set()
        for contribution in self.contributions:
            self._validate_contribution(contribution)
            if contribution.slot_id in seen_slots:
                raise TaskDagLifecycleError("coordination frame has duplicate contribution slots")
            seen_slots.add(contribution.slot_id)

    @classmethod
    def empty(
        cls,
        *,
        dag_id: str,
        group_id: str,
        run_id: UUID,
        tenant_id: str,
        expected_slots: tuple[str, ...],
    ) -> CoordinationFrame:
        """Create a declared fan-in frame before any branch contribution arrives."""
        return cls(
            dag_id=dag_id,
            group_id=group_id,
            run_id=run_id,
            tenant_id=tenant_id,
            expected_slots=expected_slots,
        )

    def _validate_contribution(self, contribution: object) -> None:
        if not isinstance(contribution, GraphContribution):
            raise TaskDagLifecycleError("coordination frame has an invalid contribution")
        if (
            contribution.dag_id != self.dag_id
            or contribution.group_id != self.group_id
            or contribution.run_id != self.run_id
        ):
            raise TaskDagLifecycleError("contribution does not belong to this coordination frame")
        if contribution.tenant_id != self.tenant_id:
            raise TaskDagLifecycleError("contribution tenant does not match coordination frame")
        if contribution.slot_id not in self.expected_slots:
            raise TaskDagLifecycleError("unexpected contribution slot")

    def add(self, contribution: GraphContribution) -> CoordinationFrame:
        """Add one branch contribution, rejecting conflicting duplicate slots."""
        self._validate_contribution(contribution)
        for existing in self.contributions:
            if existing.slot_id != contribution.slot_id:
                continue
            if existing == contribution:
                return self
            raise TaskDagLifecycleError("conflicting duplicate slot contribution")
        return CoordinationFrame(
            dag_id=self.dag_id,
            group_id=self.group_id,
            run_id=self.run_id,
            tenant_id=self.tenant_id,
            expected_slots=self.expected_slots,
            contributions=(*self.contributions, contribution),
        )

    def require_complete(self) -> tuple[GraphContribution, ...]:
        """Return contributions in declared slot order or reject an incomplete join."""
        by_slot = {contribution.slot_id: contribution for contribution in self.contributions}
        missing = tuple(slot for slot in self.expected_slots if slot not in by_slot)
        if missing:
            raise TaskDagLifecycleError("missing expected slots for coordination frame")
        return tuple(by_slot[slot] for slot in self.expected_slots)


@dataclass(frozen=True, slots=True)
class FanInResolution:
    """Closed resolved join evidence with no Blackboard payload bytes."""

    fan_in_ref: FanInRef
    dag_id: str
    group_id: str
    run_id: UUID
    tenant_id: str
    contribution_refs: tuple[ContributionRef, ...]
    schema_version: str = "contextunity.fan-in-resolution/v1"

    def __post_init__(self) -> None:
        for field_name, value in (
            ("dag_id", self.dag_id),
            ("group_id", self.group_id),
            ("tenant_id", self.tenant_id),
        ):
            validate_canonical_identifier(value, field_name=field_name)
        validate_uuid(self.run_id, field_name="fan-in run_id")
        if self.schema_version != "contextunity.fan-in-resolution/v1":
            raise TaskDagLifecycleError("unsupported fan-in resolution schema version")
        if not self.contribution_refs or len(self.contribution_refs) > MAX_EVIDENCE_REFS:
            raise TaskDagLifecycleError("fan-in resolution has invalid contribution references")
        if len(set(self.contribution_refs)) != len(self.contribution_refs):
            raise TaskDagLifecycleError("fan-in resolution contribution references must be unique")
        for contribution_ref in self.contribution_refs:
            _ = _require_contribution_ref(contribution_ref)

    @classmethod
    def from_complete_frame(cls, frame: CoordinationFrame) -> FanInResolution:
        """Build the deterministic join receipt only after full frame validation."""
        contributions = frame.require_complete()
        ref_material = f"{frame.run_id}:{frame.dag_id}:{frame.group_id}"
        return cls(
            fan_in_ref=FanInRef(uuid5(NAMESPACE_URL, f"contextunity:fan-in:v1:{ref_material}")),
            dag_id=frame.dag_id,
            group_id=frame.group_id,
            run_id=frame.run_id,
            tenant_id=frame.tenant_id,
            contribution_refs=tuple(item.contribution_ref for item in contributions),
        )


__all__ = [
    "ContributionPayloadRef",
    "CoordinationFrame",
    "DAG_CONTRIBUTION_STATE_KEY",
    "FanInResolution",
    "FanoutContributionRequest",
    "FanoutSlot",
    "FanoutTopology",
    "GraphContribution",
    "TaskDagLifecycleError",
    "parse_fanout_contribution_request",
    "payload_ref_from_pass_by_ref_envelope",
]
