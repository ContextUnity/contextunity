"""Expected-red public contracts for the settled Engram fail-closed boundary."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    decode_cell_source_command,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    ProposeEngramInput,
)


def _engram_payload() -> dict[str, object]:
    return {
        "operation_id": uuid4(),
        "markdown": "# fail closed\n",
        "kind": EngramKind.RUNBOOK,
        "linked_cell_ids": (uuid4(),),
        "evidence_refs": ({"kind": "brain_cell", "id": str(uuid4())},),
        "submitted_confidence": 0.5,
    }


@pytest.mark.unit
@pytest.mark.parametrize(
    ("name", "payload", "parser"),
    (
        ("command submitted confidence bool", {"submitted_confidence": True}, EngramCommand.model_validate),
        ("command submitted confidence string", {"submitted_confidence": "0.5"}, EngramCommand.model_validate),
        (
            "command expected revision string",
            {"previous_engram_id": uuid4(), "expected_revision": "1"},
            EngramCommand.model_validate,
        ),
        ("proposal submitted confidence bool", {"submitted_confidence": True}, ProposeEngramInput.model_validate),
        ("proposal submitted confidence string", {"submitted_confidence": "0.5"}, ProposeEngramInput.model_validate),
    ),
)
def test_engram_command_and_proposal_wire_scalars_reject_coercion(
    name: str, payload: dict[str, object], parser: Callable[[object], object]
) -> None:
    del name
    values = _engram_payload()
    values.update(payload)
    with pytest.raises(ValueError):
        parser(values)


@pytest.mark.unit
@pytest.mark.parametrize(("kind", "payload"), (("query", {"limit": True}), ("history", {"limit": "1"})))
def test_engram_query_and_history_limits_reject_coercion(kind: str, payload: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        if kind == "query":
            EngramQuery.model_validate(payload)
        else:
            EngramHistoryQuery.model_validate(payload)


@pytest.mark.unit
@pytest.mark.parametrize("redaction_status", ("not_redacted", "redacted"))
def test_cell_source_command_parses_owner_resolved_redaction_status(redaction_status: str) -> None:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a"),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key="source-a"),
        scope_path="engram.redaction",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="expected-red", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="record-a",
                search_text="source content must not escape redaction errors",
                presentation=KnowledgePresentation(filename="source.txt"),
            ),
        ),
    ).model_dump(mode="json")

    parsed = decode_cell_source_command({**command, "redaction_status": redaction_status})

    assert parsed.model_dump(mode="json")["redaction_status"] == redaction_status
