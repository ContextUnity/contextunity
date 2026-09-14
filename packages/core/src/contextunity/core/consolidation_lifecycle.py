"""Closed, Brain-owned durable lifecycle records for consolidation runs."""

from __future__ import annotations

from typing import Literal
from uuid import UUID, uuid4

from pydantic import ConfigDict, Field, model_validator

from .consolidation_curation import ConsolidationCurationLifecycle, ConsolidationCurationState
from .sdk.types import StrictPayloadModel

ConsolidationActivitySlot = Literal[
    "grouping",
    "support_contradiction",
    "draft",
    "quality",
]
CONSOLIDATION_ACTIVITY_SLOTS: tuple[ConsolidationActivitySlot, ...] = (
    "grouping",
    "support_contradiction",
    "draft",
    "quality",
)
ConsolidationActivityState = Literal["planned", "started", "completed", "failed", "no_change"]
ConsolidationActivityFailure = Literal["execution_failed", "result_invalid", "receipt_missing", "status_invalid"]
ConsolidationActivityNoChangeReason = Literal["snapshot_unavailable", "worker_no_change", "gate_off"]
ConsolidationPlanningState = Literal["planned", "no_change"]
_ACTIVITY_FAILURES: tuple[ConsolidationActivityFailure, ...] = (
    "execution_failed",
    "result_invalid",
    "receipt_missing",
    "status_invalid",
)


class GraphFanInRef(StrictPayloadModel):
    """One payload-free branch result reference consumed by deterministic fan-in."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=256)
    slot_id: ConsolidationActivitySlot
    payload_ref: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConsolidationActivity(StrictPayloadModel):
    """One Brain-planned Worker slot with an append-only, closed state progression."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    activity_id: UUID
    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID
    slot_id: ConsolidationActivitySlot
    states: tuple[ConsolidationActivityState, ...] = Field(min_length=1, max_length=3)
    fan_in_ref: GraphFanInRef | None = None
    failure: ConsolidationActivityFailure | None = None
    udb_case_id: UUID | None = None
    no_change_reason: ConsolidationActivityNoChangeReason | None = None

    @model_validator(mode="after")
    def _validate_progression(self) -> "ConsolidationActivity":
        """Reject rewrites, foreign fan-in, and unredacted failure detail."""
        expected_states = {
            "planned": (("planned",),),
            "started": (("planned", "started"),),
            "completed": (("planned", "started", "completed"),),
            "failed": (("planned", "started", "failed"),),
            "no_change": (("planned", "no_change"), ("planned", "started", "no_change")),
        }
        terminal = self.states[-1]
        if self.states not in expected_states[terminal]:
            raise ValueError("consolidation activity states must advance monotonically")
        if terminal == "completed":
            reference = self.fan_in_ref
            if reference is None:
                raise ValueError("completed consolidation activity requires a fan-in reference")
            if (reference.run_id, reference.tenant_id, reference.slot_id) != (
                self.run_id,
                self.tenant_id,
                self.slot_id,
            ):
                raise ValueError("consolidation activity fan-in reference violates the owner fence")
            if self.failure is not None or self.udb_case_id is not None or self.no_change_reason is not None:
                raise ValueError("completed consolidation activity cannot carry a failure receipt")
        elif self.fan_in_ref is not None:
            raise ValueError("unfinished consolidation activity cannot carry a fan-in reference")
        if terminal == "failed":
            if self.failure is None:
                raise ValueError("failed consolidation activity requires a closed failure code")
            if self.no_change_reason is not None:
                raise ValueError("failed consolidation activity cannot carry a no-change reason")
        elif terminal == "no_change":
            if self.no_change_reason is None:
                raise ValueError("no-change consolidation activity requires a closed reason")
            if self.failure is not None or self.udb_case_id is not None:
                raise ValueError("no-change consolidation activity cannot carry a failure receipt")
        elif self.failure is not None or self.udb_case_id is not None or self.no_change_reason is not None:
            raise ValueError("non-failed consolidation activity cannot carry a failure receipt")
        return self

    @property
    def state(self) -> ConsolidationActivityState:
        """Return the terminal value of the validated append-only progression."""
        return self.states[-1]

    def start(self) -> "ConsolidationActivity":
        """Record the only permitted non-terminal transition for this slot."""
        if self.states != ("planned",):
            raise ValueError("consolidation activity is not planned")
        return ConsolidationActivity.model_validate(
            {**self.model_dump(mode="python"), "states": ("planned", "started")}
        )

    def complete(self, reference: GraphFanInRef) -> "ConsolidationActivity":
        """Record a verified fan-in receipt after the slot has started."""
        if self.states != ("planned", "started"):
            raise ValueError("consolidation activity is not running")
        return ConsolidationActivity.model_validate(
            {
                **self.model_dump(mode="python"),
                "states": ("planned", "started", "completed"),
                "fan_in_ref": reference,
            }
        )

    def fail(
        self,
        failure: ConsolidationActivityFailure,
        *,
        udb_case_id: UUID | None = None,
    ) -> "ConsolidationActivity":
        """Record a redacted failure code and optional run-linked UDB receipt."""
        if self.states != ("planned", "started"):
            raise ValueError("consolidation activity is not running")
        if failure not in _ACTIVITY_FAILURES:
            raise ValueError("consolidation activity failure code is not closed")
        return ConsolidationActivity.model_validate(
            {
                **self.model_dump(mode="python"),
                "states": ("planned", "started", "failed"),
                "failure": failure,
                "udb_case_id": udb_case_id,
            }
        )

    def close_no_change(
        self,
        reason: ConsolidationActivityNoChangeReason,
    ) -> "ConsolidationActivity":
        """Close an expected no-output slot while retaining any start receipt."""
        if self.state not in ("planned", "started"):
            raise ValueError("consolidation activity is already terminal")
        return ConsolidationActivity.model_validate(
            {
                **self.model_dump(mode="python"),
                "states": (*self.states, "no_change"),
                "no_change_reason": reason,
            }
        )


class ConsolidationRunLifecycle(StrictPayloadModel):
    """Typed Brain plan, Worker slot receipts, and Curator outcome for one run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID | None = None
    planning_state: ConsolidationPlanningState
    activities: tuple[ConsolidationActivity, ...] = ()
    curation: ConsolidationCurationLifecycle | None = None

    @model_validator(mode="after")
    def _validate_lifecycle(self) -> "ConsolidationRunLifecycle":
        """Fence every child receipt to the Brain-owned plan and fixed slot set."""
        if self.planning_state == "no_change":
            if self.snapshot_id is not None or self.activities or self.curation is not None:
                raise ValueError("no-change consolidation plan cannot create activity or curation work")
            return self
        if self.snapshot_id is None:
            raise ValueError("planned consolidation lifecycle requires an intended snapshot")
        if tuple(activity.slot_id for activity in self.activities) != CONSOLIDATION_ACTIVITY_SLOTS:
            raise ValueError("planned consolidation lifecycle requires every activity slot exactly once")
        owner = (self.run_id, self.tenant_id, self.project_id, self.plan_digest, self.snapshot_id)
        for activity in self.activities:
            if (
                activity.run_id,
                activity.tenant_id,
                activity.project_id,
                activity.plan_digest,
                activity.snapshot_id,
            ) != owner:
                raise ValueError("consolidation activity violates the lifecycle owner fence")
        if self.curation is not None:
            if any(activity.state != "completed" for activity in self.activities):
                raise ValueError("consolidation curation requires every activity to complete")
            if (
                self.curation.run_id,
                self.curation.tenant_id,
                self.curation.project_id,
                self.curation.plan_digest,
                self.curation.snapshot_id,
            ) != owner:
                raise ValueError("consolidation curation violates the lifecycle owner fence")
        return self

    @classmethod
    def planned(
        cls,
        *,
        run_id: UUID,
        tenant_id: str,
        project_id: str,
        plan_digest: str,
        snapshot_id: UUID,
    ) -> "ConsolidationRunLifecycle":
        """Create the four immutable Brain-planned Worker activity records."""
        return cls(
            run_id=run_id,
            tenant_id=tenant_id,
            project_id=project_id,
            plan_digest=plan_digest,
            snapshot_id=snapshot_id,
            planning_state="planned",
            activities=tuple(
                ConsolidationActivity(
                    activity_id=uuid4(),
                    run_id=run_id,
                    tenant_id=tenant_id,
                    project_id=project_id,
                    plan_digest=plan_digest,
                    snapshot_id=snapshot_id,
                    slot_id=slot,
                    states=("planned",),
                )
                for slot in CONSOLIDATION_ACTIVITY_SLOTS
            ),
        )

    @classmethod
    def no_change(
        cls,
        *,
        run_id: UUID,
        tenant_id: str,
        project_id: str,
        plan_digest: str,
    ) -> "ConsolidationRunLifecycle":
        """Record an evidence-insufficient plan without manufacturing activity work."""
        return cls(
            run_id=run_id,
            tenant_id=tenant_id,
            project_id=project_id,
            plan_digest=plan_digest,
            planning_state="no_change",
        )

    def activity(self, slot_id: ConsolidationActivitySlot) -> ConsolidationActivity:
        """Return one closed slot from a planned lifecycle."""
        for activity in self.activities:
            if activity.slot_id == slot_id:
                return activity
        raise ValueError("consolidation lifecycle has no activity slot")

    def start_activity(self, slot_id: ConsolidationActivitySlot) -> "ConsolidationRunLifecycle":
        """Append the start receipt for one planned Worker slot."""
        return self._replace_activity(self.activity(slot_id).start())

    def complete_activity(self, reference: GraphFanInRef) -> "ConsolidationRunLifecycle":
        """Append a verified completion receipt for the referenced Worker slot."""
        return self._replace_activity(self.activity(reference.slot_id).complete(reference))

    def fail_activity(
        self,
        slot_id: ConsolidationActivitySlot,
        failure: ConsolidationActivityFailure,
        *,
        udb_case_id: UUID | None = None,
    ) -> "ConsolidationRunLifecycle":
        """Append a redacted failure receipt for a running Worker slot."""
        return self._replace_activity(self.activity(slot_id).fail(failure, udb_case_id=udb_case_id))

    def close_no_change(
        self,
        reason: ConsolidationActivityNoChangeReason,
    ) -> "ConsolidationRunLifecycle":
        """Close every uncompleted slot for one expected no-output terminal result."""
        if self.planning_state != "planned" or self.curation is not None:
            raise ValueError("only an uncurated planned lifecycle can close as no-change")
        return ConsolidationRunLifecycle.model_validate(
            {
                **self.model_dump(mode="python"),
                "activities": tuple(activity.close_no_change(reason) for activity in self.activities),
            }
        )

    def start_curation(self) -> "ConsolidationRunLifecycle":
        """Record Brain's sole Curator invocation after all slots complete."""
        if self.planning_state != "planned" or self.snapshot_id is None:
            raise ValueError("only a planned consolidation lifecycle can start curation")
        if self.curation is not None:
            raise ValueError("consolidation curation has already started")
        if any(activity.state != "completed" for activity in self.activities):
            raise ValueError("consolidation curation requires every activity to complete")
        return ConsolidationRunLifecycle.model_validate(
            {
                **self.model_dump(mode="python"),
                "curation": ConsolidationCurationLifecycle(
                    run_id=self.run_id,
                    tenant_id=self.tenant_id,
                    project_id=self.project_id,
                    plan_digest=self.plan_digest,
                    snapshot_id=self.snapshot_id,
                    states=("started",),
                ),
            }
        )

    def finish_curation(
        self,
        state: Literal["written", "no_change", "review_required", "failed"],
        *,
        udb_case_id: UUID | None = None,
    ) -> "ConsolidationRunLifecycle":
        """Append one redacted terminal Curator outcome."""
        if self.curation is None:
            raise ValueError("consolidation curation has not started")
        return ConsolidationRunLifecycle.model_validate(
            {
                **self.model_dump(mode="python"),
                "curation": self.curation.finish(state, udb_case_id=udb_case_id),
            }
        )

    def is_successor_of(self, previous: "ConsolidationRunLifecycle") -> bool:
        """Return whether this lifecycle preserves every prior immutable receipt."""
        identity = (self.run_id, self.tenant_id, self.project_id, self.plan_digest, self.snapshot_id)
        previous_identity = (
            previous.run_id,
            previous.tenant_id,
            previous.project_id,
            previous.plan_digest,
            previous.snapshot_id,
        )
        if identity != previous_identity or self.planning_state != previous.planning_state:
            return False
        if len(self.activities) != len(previous.activities):
            return False
        for current, prior in zip(self.activities, previous.activities, strict=True):
            if (
                current.activity_id != prior.activity_id
                or current.states[: len(prior.states)] != prior.states
                or (current.states == prior.states and current != prior)
            ):
                return False
        if previous.curation is None:
            return True
        if self.curation is None:
            return False
        return self.curation.states[: len(previous.curation.states)] == previous.curation.states and (
            self.curation.states != previous.curation.states or self.curation == previous.curation
        )

    def _replace_activity(self, replacement: ConsolidationActivity) -> "ConsolidationRunLifecycle":
        """Replace one validated immutable slot record without changing its position."""
        return ConsolidationRunLifecycle.model_validate(
            {
                **self.model_dump(mode="python"),
                "activities": tuple(
                    replacement if activity.slot_id == replacement.slot_id else activity for activity in self.activities
                ),
            }
        )


__all__ = (
    "CONSOLIDATION_ACTIVITY_SLOTS",
    "ConsolidationActivity",
    "ConsolidationActivityFailure",
    "ConsolidationActivityNoChangeReason",
    "ConsolidationActivitySlot",
    "ConsolidationActivityState",
    "ConsolidationCurationLifecycle",
    "ConsolidationCurationState",
    "ConsolidationPlanningState",
    "ConsolidationRunLifecycle",
    "GraphFanInRef",
)
