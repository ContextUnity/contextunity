"""Strict public proposal-input contracts for Engrams."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.engrams import (
    EngramKind,
    ProposeEngramInput,
    decode_propose_engram_input,
    encode_propose_engram_input,
)


def _proposal(**changes: object) -> ProposeEngramInput:
    values: dict[str, object] = {
        "operation_id": uuid4(),
        "markdown": "# review draft\n",
        "kind": EngramKind.RUNBOOK,
        "linked_cell_ids": (uuid4(),),
        "evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},),
        "submitted_confidence": 0.8,
    }
    values.update(changes)
    return ProposeEngramInput.model_validate(values)


@pytest.mark.unit
def test_propose_input_round_trips_and_digest_ignores_only_retry_identity() -> None:
    proposal = _proposal()
    replay = proposal.model_copy(update={"operation_id": uuid4()})

    assert decode_propose_engram_input(encode_propose_engram_input(proposal)) == proposal
    assert replay.canonical_digest() == proposal.canonical_digest()
    assert proposal.model_copy(update={"markdown": "# changed\n"}).canonical_digest() != proposal.canonical_digest()


@pytest.mark.unit
@pytest.mark.parametrize(
    "forbidden",
    [
        "tenant_id",
        "source_hash",
        "scope_path",
        "visibility",
        "materialization_state",
        "governance_state",
        "previous_engram_id",
        "expected_revision",
    ],
)
def test_propose_input_rejects_caller_selected_authority_fields(forbidden: str) -> None:
    with pytest.raises(ValueError):
        _proposal(**{forbidden: str(uuid4())})


@pytest.mark.unit
def test_propose_input_rejects_duplicate_closed_evidence_identity() -> None:
    reference = {"kind": "brain_cell", "id": str(uuid4())}
    with pytest.raises(ValueError, match="evidence_refs must be unique"):
        _proposal(evidence_refs=(reference, reference))
