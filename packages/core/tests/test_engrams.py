"""Strict public Engram contract tests."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from hashlib import sha256
from itertools import product
from uuid import uuid4

import pytest
from contextunity.core.cell_source import CellSourceVisibility
from contextunity.core.engram_cache import (
    EngramRedactionStatus,
    EngramReviewerState,
    EngramSourceType,
    engram_cache_key,
)
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramDependencyReceipt,
    EngramEligibilityDecision,
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramEvidenceSnapshotPin,
    EngramEvidenceUuidRef,
    EngramGovernanceState,
    EngramKind,
    EngramMaterializationState,
    EngramProvenanceReceipt,
    EngramRecord,
    ProposeEngramInput,
    RejectEngramInput,
    decode_engram_command,
    decode_engram_record,
    encode_engram_command,
    encode_engram_record,
)
from contextunity.core.search_cells import CellVisibility, SearchScope
from pydantic import TypeAdapter, ValidationError

_ALLOWED_LIFECYCLE_GOVERNANCE_PAIRS: tuple[tuple[EngramMaterializationState, EngramGovernanceState], ...] = (
    (EngramMaterializationState.DRAFT, EngramGovernanceState.REVIEW_REQUIRED),
    (EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL),
    (EngramMaterializationState.ACTIVE, EngramGovernanceState.BLOCKED),
    (EngramMaterializationState.SUPERSEDED, EngramGovernanceState.PROVISIONAL),
    (EngramMaterializationState.SUPERSEDED, EngramGovernanceState.BLOCKED),
    (EngramMaterializationState.ARCHIVED, EngramGovernanceState.PROVISIONAL),
    (EngramMaterializationState.ARCHIVED, EngramGovernanceState.REVIEW_REQUIRED),
    (EngramMaterializationState.ARCHIVED, EngramGovernanceState.BLOCKED),
    (EngramMaterializationState.REJECTED, EngramGovernanceState.REVIEW_REQUIRED),
    (EngramMaterializationState.REJECTED, EngramGovernanceState.BLOCKED),
)
_FORBIDDEN_LIFECYCLE_GOVERNANCE_PAIRS = tuple(
    pair
    for pair in product(EngramMaterializationState, EngramGovernanceState)
    if pair not in _ALLOWED_LIFECYCLE_GOVERNANCE_PAIRS
)

_EVIDENCE_REF_ADAPTER: TypeAdapter[EngramEvidenceRef] = TypeAdapter(EngramEvidenceRef)


def _owner_evidence_payloads() -> tuple[dict[str, object], ...]:
    return (
        {"kind": "brain_synapse", "id": str(uuid4())},
        {"kind": "final_verdict", "id": str(uuid4())},
        {"kind": "execution_trace", "id": str(uuid4())},
        {"kind": "debug_case", "id": str(uuid4()), "occurrence_id": str(uuid4())},
        {
            "kind": "execution_trace_artifact",
            "artifact_ref": {
                "artifact_id": str(uuid4()),
                "identity": {
                    "tenant_id": "tenant",
                    "project_id": "project",
                    "user_id": "user",
                    "trace_id": str(uuid4()),
                    "graph_run_id": str(uuid4()),
                    "invocation_id": str(uuid4()),
                    "provider_attempt_id": str(uuid4()),
                    "artifact_kind": "model_io",
                },
                "capture_state": "captured",
                "storage_state": "hot",
                "content_digest": "hmac-sha256:" + "c" * 64,
                "request_bytes": 0,
                "response_bytes": 0,
            },
        },
    )


def _owner_receipt(evidence_ref: EngramEvidenceRef, *, source_hash: str = "e" * 64) -> EngramEvidenceOwnerReceipt:
    return EngramEvidenceOwnerReceipt.from_owner_resolution(
        evidence_ref=evidence_ref,
        source_hash=source_hash,
        source_scope=SearchScope(mode="exact", path="planner.engram"),
        visibility="tenant",
        owner_user_id="user",
        source_visibility="user",
    )


@dataclass(frozen=True)
class _CacheKeyInputs:
    """One independently mutable set of validated cache-key inputs."""

    content_hash: str = "a" * 64
    source_hash: str = "b" * 64
    scope: SearchScope = field(
        default_factory=lambda: SearchScope(mode="descendants", path="planner.engram", max_depth=1)
    )
    visibility: CellVisibility = "tenant"
    source_visibility: CellSourceVisibility = "tenant"
    redaction_status: EngramRedactionStatus = "not_redacted"
    source_type: EngramSourceType = "manual"
    reviewer_state: EngramReviewerState = "not_required"

    def key(self) -> str:
        return engram_cache_key(
            content_hash=self.content_hash,
            source_hash=self.source_hash,
            scope=self.scope,
            visibility=self.visibility,
            source_visibility=self.source_visibility,
            redaction_status=self.redaction_status,
            source_type=self.source_type,
            reviewer_state=self.reviewer_state,
        )


def _command(**changes: object) -> EngramCommand:
    values: dict[str, object] = {
        "operation_id": uuid4(),
        "markdown": "# topology\n",
        "kind": EngramKind.TOPOLOGY,
        "linked_cell_ids": (uuid4(),),
        "evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},),
        "submitted_confidence": 0.9,
    }
    values.update(changes)
    return EngramCommand.model_validate(values)


def _record(
    materialization_state: EngramMaterializationState,
    governance_state: EngramGovernanceState,
) -> EngramRecord:
    """Build one minimal valid record through ordinary validated constructors."""
    cell_id = uuid4()
    markdown = "# topology\n"
    source_hash = "a" * 64
    reviewer_state = "pending" if materialization_state is EngramMaterializationState.DRAFT else "not_required"
    provenance = EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash="b" * 64,
        dependency_ids=(str(cell_id),),
        dependencies=(
            EngramDependencyReceipt(
                cell_id=cell_id,
                content_hash="sha256:" + "c" * 64,
                source_id=uuid4(),
                source_revision_id=uuid4(),
                manifest_hash="sha256:" + "d" * 64,
                scope_path="planner.engram",
                visibility="tenant",
                owner_user_id=None,
            ),
        ),
        scope=SearchScope(mode="exact", path="planner.engram"),
        visibility="tenant",
    )

    return EngramRecord(
        engram_id=uuid4(),
        revision=1,
        kind=EngramKind.TOPOLOGY,
        markdown=markdown,
        content_hash=sha256(markdown.encode("utf-8")).hexdigest(),
        source_hash=source_hash,
        materialization_state=materialization_state,
        governance_state=governance_state,
        eligibility=EngramEligibilityDecision(
            eligible=(
                materialization_state is EngramMaterializationState.ACTIVE
                and governance_state is EngramGovernanceState.PROVISIONAL
            ),
            reason=(
                "eligible"
                if materialization_state is EngramMaterializationState.ACTIVE
                and governance_state is EngramGovernanceState.PROVISIONAL
                else governance_state.value
            ),
            policy_version="test/v1",
        ),
        submitted_confidence=0.9,
        effective_confidence=0.5,
        cap_policy_version="contextunity.engram-curation/v1",
        scope_path="planner.engram",
        visibility="tenant",
        cache_key=engram_cache_key(
            content_hash=sha256(markdown.encode("utf-8")).hexdigest(),
            source_hash=source_hash,
            scope=provenance.scope,
            visibility=provenance.visibility,
            source_visibility=provenance.source_visibility,
            redaction_status=provenance.redaction_status,
            source_type=provenance.source_type,
            reviewer_state=reviewer_state,
        ),
        cache_scope=provenance.scope,
        reviewer_state=reviewer_state,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        provenance=provenance,
    )


def _record_with_owner_receipts(
    evidence_payloads: tuple[dict[str, object], ...],
    receipts: tuple[EngramEvidenceOwnerReceipt, ...],
) -> EngramRecord:
    record = _record(EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL)
    values = record.model_dump(mode="json")
    provenance = record.provenance.model_dump(mode="json")
    values["evidence_refs"] = evidence_payloads
    provenance["owner_receipts"] = receipts
    values["provenance"] = provenance
    return EngramRecord.model_validate(values)


@pytest.mark.unit
def test_command_round_trip_is_strict_and_digest_stable() -> None:
    command = _command()

    assert decode_engram_command(encode_engram_command(command)) == command
    assert command.canonical_digest() == command.model_copy().canonical_digest()


@pytest.mark.unit
def test_command_digest_ignores_retry_operation_id_and_preserves_unicode_content() -> None:
    command = _command(markdown="# топология\n")
    replay = command.model_copy(update={"operation_id": uuid4()})
    changed_request = command.model_copy(update={"markdown": "# updated topology\n"})

    assert replay.canonical_digest() == command.canonical_digest()
    assert changed_request.canonical_digest() != command.canonical_digest()


@pytest.mark.unit
def test_command_target_scope_defaults_validates_and_binds_the_retry_digest() -> None:
    command = _command()
    child_scope = SearchScope(mode="descendants", path="planner", max_depth=1)
    bounded = EngramCommand.model_validate(command.model_dump(mode="json") | {"target_scope": child_scope})

    assert command.target_scope == SearchScope(mode="tenant")
    assert bounded.target_scope == child_scope
    assert bounded.canonical_digest() != command.canonical_digest()
    with pytest.raises(ValidationError):
        EngramCommand.model_validate(command.model_dump(mode="json") | {"target_scope": {"mode": "exact"}})


@pytest.mark.unit
def test_command_snapshot_pins_must_cover_exactly_the_ordered_evidence_set() -> None:
    first, second = uuid4(), uuid4()
    values = _command(
        evidence_refs=(
            {"kind": "brain_cell", "id": str(first)},
            {"kind": "execution_trace", "id": str(second)},
        )
    ).model_dump(mode="json")
    pins = (
        EngramEvidenceSnapshotPin(
            evidence_ref=EngramEvidenceUuidRef(kind="brain_cell", id=first), source_hash="a" * 64
        ),
        EngramEvidenceSnapshotPin(
            evidence_ref=EngramEvidenceUuidRef(kind="execution_trace", id=second), source_hash="b" * 64
        ),
    )
    pinned = EngramCommand.model_validate(values | {"expected_evidence_pins": pins})

    assert pinned.expected_evidence_pins == pins
    assert pinned.canonical_digest() != EngramCommand.model_validate(values).canonical_digest()
    with pytest.raises(ValidationError, match="exactly match"):
        EngramCommand.model_validate(values | {"expected_evidence_pins": pins[:1]})
    with pytest.raises(ValidationError, match="exactly match"):
        EngramCommand.model_validate(values | {"expected_evidence_pins": tuple(reversed(pins))})


@pytest.mark.unit
@pytest.mark.parametrize("input_type", (EngramCommand, ProposeEngramInput))
@pytest.mark.parametrize(
    ("reference", "attribute", "replacement"),
    (
        ({"kind": "brain_cell", "id": str(uuid4())}, "id", uuid4()),
        (
            {
                "kind": "cell_edge_revision",
                "edge_id": str(uuid4()),
                "revision_id": str(uuid4()),
                "content_hash": "a" * 64,
            },
            "content_hash",
            "b" * 64,
        ),
        (
            {
                "kind": "execution_trace_artifact",
                "artifact_ref": {
                    "artifact_id": str(uuid4()),
                    "identity": {
                        "tenant_id": "tenant",
                        "project_id": "project",
                        "user_id": "user",
                        "trace_id": str(uuid4()),
                        "graph_run_id": str(uuid4()),
                        "invocation_id": str(uuid4()),
                        "provider_attempt_id": str(uuid4()),
                        "artifact_kind": "model_io",
                    },
                    "capture_state": "captured",
                    "storage_state": "hot",
                    "content_digest": "hmac-sha256:" + "c" * 64,
                    "request_bytes": 0,
                    "response_bytes": 0,
                },
            },
            "artifact_ref",
            object(),
        ),
    ),
)
def test_engram_evidence_refs_are_deeply_immutable_and_cannot_drift_digest(
    input_type: type[EngramCommand] | type[ProposeEngramInput],
    reference: dict[str, object],
    attribute: str,
    replacement: object,
) -> None:
    values: dict[str, object] = {
        "operation_id": uuid4(),
        "markdown": "# immutable evidence\n",
        "kind": EngramKind.TOPOLOGY,
        "linked_cell_ids": (uuid4(),),
        "evidence_refs": (reference,),
        "submitted_confidence": 0.9,
    }
    input_model = input_type.model_validate(values)
    digest = input_model.canonical_digest()

    with pytest.raises(ValidationError):
        setattr(input_model.evidence_refs[0], attribute, replacement)

    assert input_model.canonical_digest() == digest


@pytest.mark.unit
def test_record_round_trip_preserves_canonical_provenance_and_cache_contract() -> None:
    record = _record(
        EngramMaterializationState.ACTIVE,
        EngramGovernanceState.PROVISIONAL,
    )

    assert record.cache_scope == record.provenance.scope
    assert len(record.cache_key) == 64
    assert decode_engram_record(encode_engram_record(record)) == record


@pytest.mark.unit
def test_record_accepts_full_non_cell_edge_union_only_with_canonical_owner_receipts() -> None:
    evidence_payloads = _owner_evidence_payloads()
    receipts = tuple(
        sorted(
            (_owner_receipt(_EVIDENCE_REF_ADAPTER.validate_python(payload)) for payload in evidence_payloads),
            key=lambda receipt: receipt.evidence_ref.kind,
        )
    )

    record = _record_with_owner_receipts(evidence_payloads, receipts)

    assert tuple(receipt.evidence_ref.kind for receipt in record.provenance.owner_receipts) == tuple(
        sorted(str(payload["kind"]) for payload in evidence_payloads)
    )
    assert all(receipt.owner_receipt_hash == receipt.canonical_owner_receipt_hash() for receipt in receipts)


@pytest.mark.unit
def test_record_keeps_cell_and_cell_edge_only_engram_receipt_free() -> None:
    record = _record(EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL)
    values = record.model_dump(mode="json")
    values["evidence_refs"] = (
        {
            "kind": "cell_edge_revision",
            "edge_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "content_hash": "a" * 64,
        },
    )

    cell_edge_record = EngramRecord.model_validate(values)

    assert record.provenance.owner_receipts == ()
    assert cell_edge_record.provenance.owner_receipts == ()


@pytest.mark.unit
def test_provenance_rejects_duplicate_or_noncanonical_owner_receipt_identities() -> None:
    evidence_payloads = _owner_evidence_payloads()[:2]
    receipts = tuple(
        sorted(
            (_owner_receipt(_EVIDENCE_REF_ADAPTER.validate_python(payload)) for payload in evidence_payloads),
            key=lambda receipt: receipt.evidence_ref.kind,
        )
    )
    provenance = _record_with_owner_receipts(evidence_payloads, receipts).provenance.model_dump(mode="json")

    for invalid_receipts in (receipts + (receipts[0],), tuple(reversed(receipts))):
        with pytest.raises(ValueError, match="owner receipt identities must be canonical"):
            EngramProvenanceReceipt.model_validate({**provenance, "owner_receipts": invalid_receipts})


@pytest.mark.unit
def test_record_rejects_mismatched_or_tampered_non_cell_owner_receipts() -> None:
    evidence_payloads = _owner_evidence_payloads()[:2]
    receipts = tuple(
        sorted(
            (_owner_receipt(_EVIDENCE_REF_ADAPTER.validate_python(payload)) for payload in evidence_payloads),
            key=lambda receipt: receipt.evidence_ref.kind,
        )
    )

    with pytest.raises(ValueError, match="do not match owner receipts"):
        _record_with_owner_receipts(evidence_payloads[:1], receipts[1:])

    tampered = receipts[0].model_dump(mode="json")
    tampered["source_hash"] = "f" * 64
    with pytest.raises(ValueError, match="owner receipt hash is not canonical"):
        EngramEvidenceOwnerReceipt.model_validate(tampered)

    cell_reference = receipts[0].model_dump(mode="json")
    cell_reference["evidence_ref"] = {"kind": "brain_cell", "id": str(uuid4())}
    cell_reference["owner_receipt_hash"] = "a" * 64
    with pytest.raises(ValueError, match="does not require an owner receipt"):
        EngramEvidenceOwnerReceipt.model_validate(cell_reference)


@pytest.mark.unit
@pytest.mark.parametrize("input_type", (EngramCommand, ProposeEngramInput))
def test_caller_commands_reject_brain_derived_owner_receipts(
    input_type: type[EngramCommand] | type[ProposeEngramInput],
) -> None:
    with pytest.raises(ValueError, match="owner_receipts"):
        input_type.model_validate(
            {
                "operation_id": uuid4(),
                "markdown": "# topology\n",
                "kind": EngramKind.TOPOLOGY,
                "linked_cell_ids": (uuid4(),),
                "evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},),
                "submitted_confidence": 0.9,
                "owner_receipts": (),
            }
        )


@pytest.mark.unit
@pytest.mark.parametrize("scope_owner", ("cache", "provenance"))
def test_record_scopes_are_deeply_immutable_and_cannot_drift_cache_key(scope_owner: str) -> None:
    record = _record(
        EngramMaterializationState.ACTIVE,
        EngramGovernanceState.PROVISIONAL,
    )
    scope = record.cache_scope if scope_owner == "cache" else record.provenance.scope
    cache_key = record.cache_key

    with pytest.raises(ValidationError):
        scope.mode = "tenant"

    assert record.cache_scope == record.provenance.scope
    assert record.cache_key == cache_key


@pytest.mark.unit
@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("source_visibility", "unknown"),
        ("redaction_status", "redacted"),
        ("source_type", "document"),
        ("reviewer_state", "approved"),
        ("cache_stability", "volatile"),
        ("cap_policy_version", None),
        ("submitted_confidence", 1.1),
        ("effective_confidence", -0.1),
        ("cache_key", "not-a-digest"),
        ("cache_scope", {"mode": "unknown"}),
    ),
)
def test_record_rejects_malformed_persisted_governance_provenance_and_cache_fields(
    field: str,
    value: object,
) -> None:
    record = _record(EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL)

    with pytest.raises(ValueError):
        EngramRecord.model_validate(record.model_copy(update={field: value}).model_dump(mode="json"))


@pytest.mark.unit
def test_record_rejects_inconsistent_canonical_provenance_and_cache_fields() -> None:
    record = _record(EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL)

    for record_field, value in (
        ("source_visibility", "user"),
        ("cache_key", "f" * 64),
        ("reviewer_state", "pending"),
    ):
        candidate = record.model_copy(update={record_field: value})
        if candidate == record:
            continue
        with pytest.raises(ValueError):
            EngramRecord.model_validate(candidate.model_dump(mode="json"))

    alternate_scope = SearchScope(mode="exact", path="planner.other")
    alternate_cache_key = engram_cache_key(
        content_hash=record.content_hash,
        source_hash=record.source_hash,
        scope=alternate_scope,
        visibility=record.visibility,
        source_visibility=record.source_visibility,
        redaction_status=record.redaction_status,
        source_type=record.source_type,
        reviewer_state=record.reviewer_state,
    )
    alternate_scope_record = record.model_copy(
        update={"cache_scope": alternate_scope, "cache_key": alternate_cache_key}
    )

    assert alternate_cache_key != record.cache_key
    with pytest.raises(ValueError, match="canonical metadata"):
        EngramRecord.model_validate(alternate_scope_record.model_dump(mode="json"))


@pytest.mark.unit
@pytest.mark.parametrize(
    ("dimension", "candidate"),
    (
        ("content_hash", replace(_CacheKeyInputs(), content_hash="c" * 64)),
        ("source_hash", replace(_CacheKeyInputs(), source_hash="d" * 64)),
        (
            "scope_path",
            replace(_CacheKeyInputs(), scope=SearchScope(mode="descendants", path="planner.other", max_depth=1)),
        ),
        (
            "scope_max_depth",
            replace(_CacheKeyInputs(), scope=SearchScope(mode="descendants", path="planner.engram", max_depth=2)),
        ),
        ("scope_mode", replace(_CacheKeyInputs(), scope=SearchScope(mode="tenant"))),
        ("visibility", replace(_CacheKeyInputs(), visibility="public")),
        ("source_visibility", replace(_CacheKeyInputs(), source_visibility="user")),
        ("reviewer_state", replace(_CacheKeyInputs(), reviewer_state="pending")),
    ),
)
def test_cache_key_changes_for_each_accepted_mutable_identity_input(
    dimension: str,
    candidate: _CacheKeyInputs,
) -> None:
    baseline = _CacheKeyInputs()

    assert candidate.key() != baseline.key(), dimension


@pytest.mark.unit
def test_terminal_transition_inputs_bind_replay_to_the_closed_operation() -> None:
    values = {"operation_id": uuid4(), "engram_id": uuid4(), "expected_revision": 1}
    archive = ArchiveEngramInput.model_validate(values)
    reject = RejectEngramInput.model_validate(values)

    assert archive.canonical_digest() != reject.canonical_digest()
    assert archive.model_copy(update={"operation_id": uuid4()}).canonical_digest() == archive.canonical_digest()
    with pytest.raises(ValueError):
        ArchiveEngramInput.model_validate({**values, "unexpected": "value"})
    with pytest.raises(ValueError):
        RejectEngramInput.model_validate({**values, "expected_revision": 0})


@pytest.mark.unit
@pytest.mark.parametrize(
    "changes",
    [
        {"linked_cell_ids": ()},
        {"evidence_refs": ()},
        {"submitted_confidence": 1.1},
        {"previous_engram_id": uuid4()},
        {"evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},) * 2},
    ],
)
def test_command_rejects_incomplete_or_out_of_policy_input(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _command(**changes)


@pytest.mark.unit
def test_command_rejects_utf8_byte_limit_not_character_count() -> None:
    with pytest.raises(ValueError, match="256 KiB"):
        _command(markdown="€" * ((256 * 1024 // 3) + 1))


@pytest.mark.unit
@pytest.mark.parametrize(
    ("materialization_state", "governance_state"),
    _ALLOWED_LIFECYCLE_GOVERNANCE_PAIRS,
)
def test_record_accepts_every_allowed_lifecycle_governance_pair(
    materialization_state: EngramMaterializationState,
    governance_state: EngramGovernanceState,
) -> None:
    record = _record(materialization_state, governance_state)

    assert record.materialization_state is materialization_state
    assert record.governance_state is governance_state


@pytest.mark.unit
@pytest.mark.parametrize(
    ("materialization_state", "governance_state"),
    _FORBIDDEN_LIFECYCLE_GOVERNANCE_PAIRS,
)
def test_record_rejects_every_other_lifecycle_governance_pair(
    materialization_state: EngramMaterializationState,
    governance_state: EngramGovernanceState,
) -> None:
    with pytest.raises(ValueError, match="states are incompatible"):
        _record(materialization_state, governance_state)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("materialization_state", "governance_state", "eligibility"),
    (
        (
            EngramMaterializationState.ACTIVE,
            EngramGovernanceState.PROVISIONAL,
            {"eligible": False, "reason": "blocked", "policy_version": "test/v1"},
        ),
        (
            EngramMaterializationState.ACTIVE,
            EngramGovernanceState.BLOCKED,
            {"eligible": True, "reason": "eligible", "policy_version": "test/v1"},
        ),
        (
            EngramMaterializationState.DRAFT,
            EngramGovernanceState.REVIEW_REQUIRED,
            {"eligible": True, "reason": "eligible", "policy_version": "test/v1"},
        ),
    ),
)
def test_record_rejects_lifecycle_governance_eligibility_contradictions(
    materialization_state: EngramMaterializationState,
    governance_state: EngramGovernanceState,
    eligibility: dict[str, object],
) -> None:
    record = _record(materialization_state, governance_state)

    with pytest.raises(ValueError):
        EngramRecord.model_validate(
            record.model_copy(update={"eligibility": EngramEligibilityDecision.model_validate(eligibility)}).model_dump(
                mode="json"
            )
        )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("submitted_confidence", "effective_confidence"),
    ((0.4, 0.5), (0.9, 0.51)),
)
def test_record_rejects_effective_confidence_above_submitted_or_manual_cap(
    submitted_confidence: float, effective_confidence: float
) -> None:
    record = _record(EngramMaterializationState.ACTIVE, EngramGovernanceState.PROVISIONAL)

    with pytest.raises(ValueError):
        EngramRecord.model_validate(
            record.model_copy(
                update={
                    "submitted_confidence": submitted_confidence,
                    "effective_confidence": effective_confidence,
                }
            ).model_dump(mode="json")
        )
