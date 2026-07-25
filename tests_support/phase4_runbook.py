"""Closed Phase 4 golden evidence and test-only Brain runbook publication."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from types import MappingProxyType
from typing import ClassVar, Literal, Protocol
from uuid import UUID

from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.core.search_cells import CellVisibility
from contextunity.core.types import JsonDict
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Phase4Owner = Literal[
    "auth_posture",
    "brain_read_control",
    "execution_trace",
    "external_export",
    "fault_spool",
    "final_verdict",
    "outcome_observation",
    "tool_effect_replan",
    "udb_lifecycle",
]
SuiteStatus = Literal["passed", "failed"]
PHASE4_OWNER_TEST_REFS: Mapping[Phase4Owner, str] = MappingProxyType(
    {
        "auth_posture": "packages/core/tests/test_auth_posture.py",
        "brain_read_control": "services/router/tests/unit/cortex/test_brain_read_executor_control.py",
        "execution_trace": "tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py",
        "external_export": "services/router/tests/unit/test_external_telemetry.py",
        "fault_spool": "services/router/tests/unit/cortex/test_fault_spool_store.py",
        "final_verdict": "services/router/tests/unit/test_runtime_evidence_trace_adapter.py",
        "outcome_observation": "services/brain/tests/unit/test_outcome_observations.py",
        "tool_effect_replan": "services/router/tests/unit/cortex/test_router_censor.py",
        "udb_lifecycle": "tests/integration_inproc/test_brain_udb_inproc_grpc.py",
    }
)
REQUIRED_PHASE4_OWNERS: frozenset[Phase4Owner] = frozenset(PHASE4_OWNER_TEST_REFS)


class Phase4SuiteEvidence(BaseModel):
    """One allowlisted owner-suite result without raw test output."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True, strict=True)

    owner: Phase4Owner
    test_ref: str = Field(min_length=1, max_length=160, pattern=r"^[a-z0-9_./:-]+$")
    status: SuiteStatus
    passed: int = Field(ge=0, le=10_000)
    failed: int = Field(ge=0, le=10_000)
    skipped: int = Field(ge=0, le=10_000)

    @model_validator(mode="after")
    def validate_status_counts(self) -> Phase4SuiteEvidence:
        if self.test_ref != PHASE4_OWNER_TEST_REFS[self.owner]:
            raise ValueError("test_ref must match the canonical Phase 4 owner test")
        if self.status == "passed" and (self.failed != 0 or self.passed == 0):
            raise ValueError("passed suites require at least one passing test and no failures")
        if self.status == "failed" and self.failed == 0:
            raise ValueError("failed suites require at least one failed test")
        if self.passed + self.failed + self.skipped == 0:
            raise ValueError("suite evidence cannot be empty")
        return self


class Phase4RunbookEvidence(BaseModel):
    """Bounded source material for one deterministic Phase 4 runbook."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal["contextunity.phase4-runbook/v1"] = "contextunity.phase4-runbook/v1"
    phase: Literal[4] = 4
    seed: Literal[44] = 44
    evidence_kind: Literal["compositional_fixture"]
    receipt_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    suite_results: tuple[Phase4SuiteEvidence, ...] = Field(min_length=1, max_length=12)
    trace_ids: tuple[str, ...] = Field(default=(), max_length=8)

    @field_validator("trace_ids")
    @classmethod
    def validate_trace_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if len(values) != len(set(values)):
            raise ValueError("trace_ids must be unique")
        for value in values:
            UUID(value)
        return values

    @model_validator(mode="after")
    def validate_suite_owners(self) -> Phase4RunbookEvidence:
        owners = [suite.owner for suite in self.suite_results]
        if len(owners) != len(set(owners)):
            raise ValueError("suite owners must be unique")
        if frozenset(owners) != REQUIRED_PHASE4_OWNERS:
            raise ValueError("suite evidence must cover every Phase 4 owner")
        return self


class RenderedPhase4Runbook(BaseModel):
    """Exact documentation BrainCell input derived from closed evidence."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True, strict=True)

    cell_id: str
    content: str = Field(max_length=4096)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    source_ref: str
    metadata: JsonDict


class BrainRunbookWriter(Protocol):
    """Narrow SDK seam used by the test harness."""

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
    ) -> ContextUnitPayload: ...


def render_phase4_runbook(evidence: Phase4RunbookEvidence) -> RenderedPhase4Runbook:
    """Render deterministic, depersonalized Markdown from closed counters and refs."""

    suites = sorted(evidence.suite_results, key=lambda item: item.owner)
    lines = [
        "# Phase 4 Golden Runbook",
        "",
        f"Schema: `{evidence.schema_version}`",
        f"Seed: `{evidence.seed}`",
        f"Evidence kind: `{evidence.evidence_kind}`",
        f"Receipt: `{evidence.receipt_hash}`",
        "",
        "| Owner | Status | Passed | Failed | Skipped | Test ref |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for suite in suites:
        lines.append(
            f"| `{suite.owner}` | `{suite.status}` | {suite.passed} | {suite.failed} | "
            f"{suite.skipped} | `{suite.test_ref}` |"
        )
    if evidence.trace_ids:
        lines.extend(("", "Trace refs:", *(f"- `{trace_id}`" for trace_id in sorted(evidence.trace_ids))))
    content = "\n".join(lines) + "\n"
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    content_hash = f"sha256:{digest}"
    metadata: JsonDict = {
        "schema": evidence.schema_version,
        "phase": evidence.phase,
        "seed": evidence.seed,
        "evidence_kind": evidence.evidence_kind,
        "receipt_hash": evidence.receipt_hash,
        "suite_count": len(suites),
        "runbook_hash": content_hash,
        "visibility": "internal",
        "production_learning_export": False,
    }
    return RenderedPhase4Runbook(
        cell_id=f"phase4-runbook-{digest[:32]}",
        content=content,
        content_hash=content_hash,
        source_ref=f"phase4/golden/seed-44/{digest}",
        metadata=metadata,
    )


async def publish_phase4_runbook(
    brain: BrainRunbookWriter,
    evidence: Phase4RunbookEvidence,
    *,
    enabled: bool = False,
) -> ContextUnitPayload | None:
    """Publish through the canonical Brain SDK only when explicitly enabled."""

    if not enabled:
        return None
    rendered = render_phase4_runbook(evidence)
    result = await brain.upsert_cell(
        tenant_id="_doc",
        cell_id=rendered.cell_id,
        cell_kind="documentation",
        content=rendered.content,
        metadata=rendered.metadata,
        scope_path="_doc.phase4.runbooks",
        content_hash=rendered.content_hash,
        source_type="documentation",
        source_ref=rendered.source_ref,
        confidence=1.0,
        visibility="tenant",
    )
    if result.get("id") != rendered.cell_id or result.get("content_hash") != rendered.content_hash:
        raise RuntimeError("Brain returned inconsistent Phase 4 runbook identity")
    return result
