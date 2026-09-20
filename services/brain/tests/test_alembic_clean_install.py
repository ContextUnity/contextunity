"""The Brain schema has the canonical five-revision Alembic chain."""

from __future__ import annotations

import sys
from pathlib import Path
from runpy import run_path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from services.brain.tests.postgres_test_store import migration_sql_for_test

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_BRAIN_ROOT = Path(__file__).resolve().parents[1]


def test_canonical_migration_chain_is_discoverable() -> None:
    assert [path.name for path in _VERSIONS.glob("*.py")] == [
        "0001_brain_v1_baseline.py",
        "0002_consolidation_run_ledger.py",
        "0003_consolidation_evidence_snapshots.py",
        "0004_consolidation_dispatch_claims.py",
        "0005_canonical_execution_trace_v1.py",
    ]


def test_migration_chain_has_a_root_baseline_and_current_head() -> None:
    """The root has no parent, while canonical trace v1 is the current head."""
    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    revisions = ScriptDirectory.from_config(config)

    baseline = revisions.get_revision("0001_brain_v1_baseline")
    consolidation = revisions.get_revision("0002_consolidation_run_ledger")
    snapshots = revisions.get_revision("0003_consolidation_evidence_snapshots")
    dispatch_claims = revisions.get_revision("0004_consolidation_dispatch_claims")
    trace_v1 = revisions.get_revision("0005_canonical_execution_trace_v1")

    assert baseline is not None
    assert baseline.down_revision is None
    assert consolidation is not None
    assert consolidation.down_revision == baseline.revision
    assert snapshots is not None
    assert snapshots.down_revision == consolidation.revision
    assert dispatch_claims is not None
    assert dispatch_claims.down_revision == snapshots.revision
    assert trace_v1 is not None
    assert trace_v1.down_revision == dispatch_claims.revision
    assert revisions.get_current_head() == trace_v1.revision
    assert tuple(
        revision.revision for revision in revisions.iterate_revisions("heads", "base")
    ) == (
        trace_v1.revision,
        dispatch_claims.revision,
        snapshots.revision,
        consolidation.revision,
        baseline.revision,
    )
    assert not hasattr(baseline.module, "downgrade")


def test_historic_migrations_freeze_each_revision_boundary() -> None:
    """Later DDL or policy builders cannot change an earlier migration."""
    baseline = (_VERSIONS / "0001_brain_v1_baseline.py").read_text()
    ledger = (_VERSIONS / "0002_consolidation_run_ledger.py").read_text()
    snapshots = (_VERSIONS / "0003_consolidation_evidence_snapshots.py").read_text()
    claims = (_VERSIONS / "0004_consolidation_dispatch_claims.py").read_text()

    assert "build_schema_sql" not in baseline
    assert "build_rls_sql" not in baseline
    assert "catalog_validation_query" not in baseline
    assert "validate_catalog_snapshot" not in baseline
    assert "_schema_consolidation" not in ledger
    assert "_schema_rls" not in ledger
    assert "consolidation_evidence_snapshots" not in ledger
    assert "dispatch_claim" not in ledger
    assert "_schema_consolidation" not in snapshots
    assert "_schema_rls" not in snapshots
    assert "consolidation_evidence_snapshots" in snapshots
    assert "dispatch_claim" not in snapshots
    assert "dispatch_claim" in claims


def test_v1_baseline_import_isolated_from_current_schema_builders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Loading the historic baseline cannot transitively import mutable current DDL."""
    current_builders = (
        "contextunity.brain.storage.postgres._schema_catalog_snapshot",
        "contextunity.brain.storage.postgres._schema_ddl",
        "contextunity.brain.storage.postgres._schema_rls",
    )
    for module in current_builders:
        monkeypatch.delitem(sys.modules, module, raising=False)

    baseline = run_path(str(_VERSIONS / "0001_brain_v1_baseline.py"))

    assert baseline["_BASELINE_VECTOR_DIMENSION"] == 768
    assert not any(module in sys.modules for module in current_builders)


def test_historic_migrations_emit_only_their_owned_schema_deltas() -> None:
    """The local migration recorder proves the predecessor has no private lease."""
    baseline = "\n".join(migration_sql_for_test("0001_brain_v1_baseline.py")).lower()
    ledger = "\n".join(migration_sql_for_test("0002_consolidation_run_ledger.py")).lower()
    snapshots = "\n".join(
        migration_sql_for_test("0003_consolidation_evidence_snapshots.py")
    ).lower()
    claims = "\n".join(migration_sql_for_test("0004_consolidation_dispatch_claims.py")).lower()
    trace_v1 = "\n".join(migration_sql_for_test("0005_canonical_execution_trace_v1.py")).lower()

    assert "consolidation_runs" not in baseline
    assert "consolidation_evidence_snapshots" not in baseline
    assert "dispatch_claim" not in baseline
    assert "consolidation_runs" in ledger
    assert "consolidation_evidence_snapshots" not in ledger
    assert "dispatch_claim" not in ledger
    assert "consolidation_evidence_snapshots" in snapshots
    assert "dispatch_claim" not in snapshots
    assert claims.count("dispatch_claim_id") == 2
    assert "execution_traces_schema_v1_check" in trace_v1
    assert claims.count("dispatch_claim_expires_at") == 2
