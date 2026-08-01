"""Brain-local UDB reporter coverage: direct app port, gate, and failure containment."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.cell_edges import CellEdgeFaultCode

from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.udb_application import UdbApplication
from contextunity.brain.udb_reporter import BrainUdbReporter


@pytest.mark.asyncio
async def test_embedding_provider_failure_uses_local_app_and_deduplicates(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))

    await reporter.report_embedding_provider_failure(
        tenant_id="acme",
        job_id="job-1",
        lease_id="lease-1",
    )
    await reporter.report_embedding_provider_failure(
        tenant_id="acme",
        job_id="job-1",
        lease_id="lease-1",
    )

    with store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 1


@pytest.mark.asyncio
async def test_cell_edge_rejection_is_ref_only_and_deduplicated(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    reporter = BrainUdbReporter(application=UdbApplication(storage=store, enabled=True))

    await reporter.report_cell_edge_rejection(
        tenant_id="acme",
        command_id="019d4929-0ef1-7e00-9234-000000000001",
        fault_code=CellEdgeFaultCode.INVALID_EVIDENCE_REF,
    )
    await reporter.report_cell_edge_rejection(
        tenant_id="acme",
        command_id="019d4929-0ef1-7e00-9234-000000000001",
        fault_code=CellEdgeFaultCode.INVALID_EVIDENCE_REF,
    )

    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT producer_id, operation_kind, fault_class, fault_code, comparison_key "
            "FROM debug_case_occurrences"
        ).fetchone()
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert row is not None
    assert count is not None and count[0] == 1
    assert row["producer_id"] == "brain:cell-edge"
    assert row["operation_kind"] == "cell_edge_mutation"
    assert row["fault_class"] == "reference_fault"
    assert row["fault_code"] == "invalid_evidence_ref"
    assert "019d4929-0ef1-7e00-9234-000000000001" not in row["comparison_key"]


@pytest.mark.asyncio
async def test_local_reporter_gate_off_and_storage_failure_never_recurse(tmp_path: Path) -> None:
    disabled_store = SqliteBrainStore(db_path=str(tmp_path / "disabled.sqlite3"), vector_dim=8)
    disabled = BrainUdbReporter(application=UdbApplication(storage=disabled_store, enabled=False))
    await disabled.report_embedding_provider_failure(
        tenant_id="acme",
        job_id="job-1",
        lease_id="lease-1",
    )
    with disabled_store.get_sqlite_connection() as db:
        count = db.execute("SELECT COUNT(*) FROM debug_case_occurrences").fetchone()
    assert count is not None and count[0] == 0

    class _BrokenApplication(UdbApplication):
        def __init__(self) -> None:
            self.calls = 0

        async def report_fault_occurrence(self, _occurrence) -> None:
            self.calls += 1
            raise RuntimeError("storage unavailable")

    broken_application = _BrokenApplication()
    broken = BrainUdbReporter(application=broken_application)
    await broken.report_embedding_provider_failure(
        tenant_id="acme",
        job_id="job-1",
        lease_id="lease-1",
    )
    assert broken_application.calls == 1
