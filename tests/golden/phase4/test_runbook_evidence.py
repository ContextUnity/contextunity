from __future__ import annotations

from operator import setitem
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.search_cells import CellVisibility
from contextunity.core.types import JsonDict
from pydantic import ValidationError

from tests_support.phase4_runbook import (
    PHASE4_OWNER_TEST_REFS,
    Phase4RunbookEvidence,
    Phase4SuiteEvidence,
    publish_phase4_runbook,
    render_phase4_runbook,
)


def _suite(**overrides: object) -> Phase4SuiteEvidence:
    values: dict[str, object] = {
        "owner": "execution_trace",
        "test_ref": PHASE4_OWNER_TEST_REFS["execution_trace"],
        "status": "passed",
        "passed": 3,
        "failed": 0,
        "skipped": 0,
    }
    values.update(overrides)
    return Phase4SuiteEvidence.model_validate(values)


def _suite_results() -> tuple[Phase4SuiteEvidence, ...]:
    return tuple(_suite(owner=owner, test_ref=test_ref) for owner, test_ref in PHASE4_OWNER_TEST_REFS.items())


def _evidence(**overrides: object) -> Phase4RunbookEvidence:
    values: dict[str, object] = {
        "evidence_kind": "compositional_fixture",
        "receipt_hash": f"sha256:{'a' * 64}",
        "suite_results": _suite_results(),
        "trace_ids": (str(uuid4()),),
    }
    values.update(overrides)
    return Phase4RunbookEvidence.model_validate(values)


def test_runbook_renderer_is_deterministic_bounded_and_raw_content_free() -> None:
    evidence = _evidence(trace_ids=())

    first = render_phase4_runbook(evidence)
    second = render_phase4_runbook(evidence)

    assert first == second
    assert first.cell_id.startswith("phase4-runbook-")
    assert first.content_hash.startswith("sha256:")
    assert len(first.content.encode("utf-8")) <= 4096
    assert first.metadata["seed"] == 44
    assert first.metadata["evidence_kind"] == "compositional_fixture"
    assert first.metadata["receipt_hash"] == f"sha256:{'a' * 64}"
    assert first.metadata["runbook_hash"] == first.content_hash
    assert "exception" not in first.content.lower()
    assert "traceback" not in first.content.lower()


def test_runbook_evidence_rejects_raw_failure_fields_unknown_owners_and_budgets() -> None:
    with pytest.raises(ValidationError):
        Phase4RunbookEvidence.model_validate(
            {
                "evidence_kind": "compositional_fixture",
                "receipt_hash": f"sha256:{'a' * 64}",
                "suite_results": _suite_results(),
                "raw_failure": "token=secret",
            }
        )
    with pytest.raises(ValidationError):
        _suite(owner="future_testman")
    with pytest.raises(ValidationError):
        _suite(test_ref="../private/output.txt")
    with pytest.raises(ValidationError, match="canonical Phase 4 owner test"):
        _suite(test_ref=PHASE4_OWNER_TEST_REFS["udb_lifecycle"])
    with pytest.raises(ValidationError):
        _suite(passed=10_001)
    with pytest.raises(ValidationError):
        _suite(status="passed", failed=1)
    with pytest.raises(ValidationError, match="at least one passing test"):
        _suite(status="passed", passed=0, skipped=1)
    with pytest.raises(ValidationError):
        _evidence(receipt_hash="sha256:not-a-digest")
    with pytest.raises(ValidationError):
        Phase4RunbookEvidence.model_validate(
            {
                "evidence_kind": "release_receipt",
                "receipt_hash": f"sha256:{'a' * 64}",
                "suite_results": _suite_results(),
            }
        )
    with pytest.raises(ValidationError, match="every Phase 4 owner"):
        Phase4RunbookEvidence(
            evidence_kind="compositional_fixture",
            receipt_hash=f"sha256:{'a' * 64}",
            suite_results=(_suite(),),
        )


def test_receipt_digest_is_part_of_durable_identity() -> None:
    first = render_phase4_runbook(_evidence(trace_ids=(), receipt_hash=f"sha256:{'a' * 64}"))
    second = render_phase4_runbook(_evidence(trace_ids=(), receipt_hash=f"sha256:{'b' * 64}"))

    assert first.cell_id != second.cell_id
    assert first.content_hash != second.content_hash


def test_phase4_owner_suite_manifest_is_immutable_and_points_to_live_tests() -> None:
    repository_root = Path(__file__).parents[3]

    with pytest.raises(TypeError):
        setitem(
            PHASE4_OWNER_TEST_REFS,
            "execution_trace",
            "tests/integration_inproc/attacker_selected.py",
        )
    for suite in _suite_results():
        assert (repository_root / suite.test_ref).is_file(), suite.test_ref


class _CapturingBrain:
    def __init__(self) -> None:
        self.calls: list[JsonDict] = []

    async def upsert_cell(
        self,
        *,
        cell_kind: str,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str = "manual",
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> JsonDict:
        call: JsonDict = {
            "cell_kind": cell_kind,
            "content": content,
            "tenant_id": tenant_id,
            "cell_id": cell_id,
            "metadata": metadata or {},
            "scope_path": scope_path,
            "content_hash": content_hash,
            "source_type": source_type,
            "source_ref": source_ref,
            "confidence": confidence,
            "visibility": visibility,
        }
        self.calls.append(call)
        return {"id": cell_id, "content_hash": content_hash, "tenant_id": tenant_id}


@pytest.mark.asyncio
async def test_publication_gate_off_never_calls_brain() -> None:
    brain = _CapturingBrain()

    result = await publish_phase4_runbook(brain, _evidence(trace_ids=()), enabled=False)

    assert result is None
    assert brain.calls == []


@pytest.mark.asyncio
async def test_publication_uses_only_documentation_contract_fields() -> None:
    brain = _CapturingBrain()
    evidence = _evidence(trace_ids=())

    result = await publish_phase4_runbook(brain, evidence, enabled=True)

    rendered = render_phase4_runbook(evidence)
    assert result is not None
    assert result["id"] == rendered.cell_id
    assert brain.calls == [
        {
            "cell_kind": "documentation",
            "content": rendered.content,
            "tenant_id": "_doc",
            "cell_id": rendered.cell_id,
            "metadata": rendered.metadata,
            "scope_path": "_doc.phase4.runbooks",
            "content_hash": rendered.content_hash,
            "source_type": "documentation",
            "source_ref": rendered.source_ref,
            "confidence": 1.0,
            "visibility": "tenant",
        }
    ]
