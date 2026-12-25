"""Curator UDB fault reporting remains reference-only and non-blocking."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import NoReturn
from uuid import uuid4

import pytest
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramHistoryEntry,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    EngramRecord,
    ProposeEngramInput,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.udb import DebugCase, FaultOccurrence
from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, source_cell_id

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


class _FailingCurationStorage:
    """Typed storage double that fails after Curator policy checks."""

    def __init__(self, failure: OSError | None = None) -> None:
        self._failure = failure or OSError("curation persistence unavailable")

    async def curate_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> NoReturn:
        raise self._failure

    async def curate_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        command: EngramCommand,
        operation_commit: EngramOperationCommit,
    ) -> EngramRecord:
        del subject, owner, command, operation_commit
        raise AssertionError("owned curation path is outside this test")

    async def get_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        del subject, owner, engram_id, scope
        raise AssertionError("owned read path is outside this test")

    async def propose_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> NoReturn:
        raise AssertionError("proposal path is outside this test")

    async def get_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> NoReturn:
        del scope
        raise AssertionError("read path is outside this test")

    async def query_engrams(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> NoReturn:
        raise AssertionError("read path is outside this test")

    async def resolve_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        raise AssertionError("evidence resolution path is outside this test")

    async def resolve_owned_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        del subject, owner, request
        raise AssertionError("owned evidence resolution path is outside this test")

    async def get_engram_history(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        query: EngramHistoryQuery,
    ) -> tuple[EngramHistoryEntry, ...]:
        raise AssertionError("history path is outside this test")


class _FailingUdbStore(SqliteBrainStore):
    """UDB delivery double that must not replace the curation exception."""

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        raise RuntimeError("UDB delivery unavailable")


def _command(cell_id: str, *, operation_id: str | None = None) -> EngramCommand:
    return EngramCommand.model_validate(
        {
            "operation_id": operation_id or str(uuid4()),
            "markdown": "# private curated source",
            "kind": EngramKind.TOPOLOGY,
            "linked_cell_ids": [cell_id],
            "evidence_refs": [{"kind": "brain_cell", "id": cell_id}],
            "submitted_confidence": 0.9,
        }
    )


def _curator(*, reporter: BrainUdbReporter, failure: OSError | None = None) -> EngramCurator:
    return EngramCurator(
        storage=_FailingCurationStorage(failure),
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
        reporter=reporter,
    )


@pytest.mark.asyncio
async def test_curation_persistence_fault_is_reference_only_and_deduplicated(
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    curator = _curator(reporter=reporter)
    operation_id = str(uuid4())
    command = _command(str(uuid4()), operation_id=operation_id)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    for _ in range(2):
        with pytest.raises(OSError, match="curation persistence unavailable"):
            await curator.curate_engram_candidate(
                subject=subject,
                tenant_id=TENANT_ID,
                user_id=USER_ID,
                project_id="platform",
                command=command,
            )

    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT producer_id, operation_kind, fault_class, fault_code, comparison_key "
            "FROM debug_case_occurrences"
        ).fetchone()
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert row is not None
    assert count is not None and count[0] == 1
    assert row["producer_id"] == "brain:engram-curator"
    assert row["operation_kind"] == "memory_synthesis"
    assert row["fault_class"] == "infra_fault"
    assert row["fault_code"] == "brain.engram.curation.storage_failure"
    assert operation_id not in row["comparison_key"]
    assert "private curated source" not in row["comparison_key"]
    assert "curation persistence unavailable" not in row["comparison_key"]


@pytest.mark.asyncio
async def test_curation_fault_does_not_write_when_udb_is_disabled(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    curator = _curator(
        reporter=BrainUdbReporter(application=UdbApplication(storage=store, enabled=False))
    )
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    with pytest.raises(OSError, match="curation persistence unavailable"):
        await curator.curate_engram_candidate(
            subject=subject,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            command=_command(str(uuid4())),
        )

    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0


@pytest.mark.asyncio
async def test_udb_delivery_failure_preserves_curation_failure(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    udb_store = _FailingUdbStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    curator = _curator(
        reporter=BrainUdbReporter(application=UdbApplication(storage=udb_store, enabled=True))
    )
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    with pytest.raises(OSError, match="curation persistence unavailable"):
        await curator.curate_engram_candidate(
            subject=subject,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            command=_command(str(uuid4())),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("udb_enabled", (True, False), ids=("enabled", "disabled"))
async def test_malformed_udb_tenant_preserves_original_curation_error(
    tmp_path: Path,
    udb_enabled: bool,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    failure = OSError(5, "curation persistence unavailable")
    curator = _curator(
        reporter=BrainUdbReporter(application=UdbApplication(storage=store, enabled=udb_enabled)),
        failure=failure,
    )
    subject = engram_subject_factory("t" * 129, USER_ID, "platform")

    with pytest.raises(OSError) as exc_info:
        await curator.curate_engram_candidate(
            subject=subject,
            tenant_id="t" * 129,
            user_id=USER_ID,
            project_id="platform",
            command=_command(str(uuid4())),
        )

    assert exc_info.value is failure
    assert exc_info.value.errno == 5
    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0


@pytest.mark.asyncio
async def test_valid_curation_is_unchanged_and_does_not_report(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
        reporter=BrainUdbReporter(application=UdbApplication(storage=store, enabled=True)),
    )
    cell_id = await source_cell_id(store)
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    created = await curator.curate_engram_candidate(
        subject=subject,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=_command(str(cell_id)),
    )

    assert created.materialization_state == "active"
    assert created.governance_state == "provisional"
    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0


@pytest.mark.asyncio
async def test_curation_gate_and_project_denials_do_not_report(
    tmp_path: Path, engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject]
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))
    command = _command(str(uuid4()))
    gated = EngramCurator(
        storage=_FailingCurationStorage(),
        settings=EngramPolicySettings(enabled=False, policy_version="test/v1"),
        reporter=reporter,
    )
    subject = engram_subject_factory(TENANT_ID, USER_ID, "platform")

    with pytest.raises(BrainValidationError, match="disabled"):
        await gated.curate_engram_candidate(
            subject=subject,
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            command=command,
        )
    with pytest.raises(ValueError, match="non-empty project_id"):
        engram_subject_factory(TENANT_ID, USER_ID, "")

    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0
