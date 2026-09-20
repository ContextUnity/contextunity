"""SQLite durable-ledger contracts for Brain consolidation runs."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import (
    ConsolidationEvidenceSnapshot,
    ConsolidationRequest,
    ConsolidationRun,
    ConsolidationRunLifecycle,
)

from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite._schema_constants import SCHEMA_VERSION
from contextunity.brain.storage.sqlite._schema_core_catalog import core_catalog_statements
from contextunity.brain.storage.sqlite._schema_engrams import engram_catalog_statements
from contextunity.brain.storage.sqlite._schema_graph_enrichment import (
    pre_consolidation_graph_enrichment_statements,
)
from contextunity.brain.storage.sqlite._schema_runtime_catalog import runtime_catalog_statements


def _request(*, operation_id: UUID | None = None, confidence: float = 0.5) -> ConsolidationRequest:
    """Build one caller request through the closed public contract."""
    return ConsolidationRequest.model_validate(
        {
            "operation_id": operation_id or uuid4(),
            "scope": {"mode": "tenant"},
            "submitted_confidence": confidence,
        }
    )


def _record(
    *,
    request: ConsolidationRequest | None = None,
    tenant_id: str = "tenant-a",
    user_id: str = "user-a",
    project_id: str = "project-a",
) -> StoredConsolidationRun:
    """Construct the Brain-owned ledger envelope without Worker state."""
    request = request or _request()
    return StoredConsolidationRun(
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        request=request,
        run=ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request.canonical_digest(),
            status="planned",
            scope=request.scope,
        ),
    )


def _snapshot(
    record: StoredConsolidationRun,
    **changes: object,
) -> ConsolidationEvidenceSnapshot:
    """Build one Brain-resolved immutable Worker analysis capability."""
    payload: dict[str, object] = {
        "snapshot_id": uuid4(),
        "run_id": record.run.run_id,
        "tenant_id": record.tenant_id,
        "project_id": record.project_id,
        "request_digest": record.run.request_digest,
        "entries": (
            {
                "evidence_ref": {"kind": "brain_synapse", "id": str(uuid4())},
                "source_hash": "a" * 64,
                "content_hash": sha256(b"redacted analysis").hexdigest(),
                "redacted_analysis": "redacted analysis",
            },
        ),
    }
    payload.update(changes)
    return ConsolidationEvidenceSnapshot.model_validate(payload)


def _create_pre_consolidation_v1_database(path: Path) -> None:
    """Materialize the released v1 catalog before CU-384 added its ledger."""
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        for statement in (
            core_catalog_statements()
            + pre_consolidation_graph_enrichment_statements()
            + runtime_catalog_statements()
            + engram_catalog_statements()
        ):
            db.execute(statement)
        db.executemany(
            "INSERT INTO schema_meta (key, value) VALUES (?, ?)",
            (
                ("schema_version", str(SCHEMA_VERSION)),
                ("canonical_document_clean_start", "v1"),
                ("brain_schema_baseline", "v1"),
            ),
        )


@pytest.mark.asyncio
async def test_sqlite_store_upgrades_exact_pre_consolidation_v1_before_validating_catalog(
    tmp_path: Path,
) -> None:
    """A released v1 SQLite database gains the immutable CU-384 ledger exactly once."""
    path = tmp_path / "pre-consolidation-v1.sqlite3"
    _create_pre_consolidation_v1_database(path)
    with sqlite3.connect(path) as db:
        assert (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'consolidation_runs'"
            ).fetchone()
            is None
        )
        assert (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                "AND name = 'idx_cell_edges_tenant_relation_edge_source'"
            ).fetchone()
            is None
        )

    store = SqliteBrainStore(db_path=str(path), vector_dim=8)
    original = _record()
    snapshot = _snapshot(original)
    created = await store.create_or_get_consolidation_run(original)
    stored_snapshot = await store.create_or_get_consolidation_evidence_snapshot(
        run=original,
        snapshot=snapshot,
    )

    with store.get_sqlite_connection() as db:
        objects = {
            str(name)
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'index', 'trigger')"
            )
        }
        claim_columns = {
            str(column_name)
            for _, column_name, *_ in db.execute("PRAGMA table_info(consolidation_runs)")
        }
    assert {
        "consolidation_runs",
        "consolidation_evidence_snapshots",
        "consolidation_evidence_snapshots_no_update",
        "consolidation_evidence_snapshots_no_delete",
    } <= objects
    assert {"dispatch_claim_id", "dispatch_claim_expires_at"} <= claim_columns
    assert created == original
    assert stored_snapshot == snapshot

    reopened = SqliteBrainStore(db_path=str(path), vector_dim=8)
    assert (
        await reopened.create_or_get_consolidation_run(_record(request=original.request))
        == original
    )
    assert (
        await reopened.get_consolidation_evidence_snapshot(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == snapshot
    )


@pytest.mark.asyncio
async def test_sqlite_ledger_create_or_get_returns_the_exact_owner_bound_replay(
    sqlite_store: SqliteBrainStore,
) -> None:
    """A retry returns its original run, while a foreign owner cannot read it."""
    original = _record()

    created = await sqlite_store.create_or_get_consolidation_run(original)
    replay = await sqlite_store.create_or_get_consolidation_run(_record(request=original.request))
    foreign = await sqlite_store.get_consolidation_run(
        tenant_id=original.tenant_id,
        user_id="user-b",
        project_id=original.project_id,
        run_id=original.run.run_id,
    )

    assert created == original
    assert replay == original
    assert foreign is None


@pytest.mark.asyncio
async def test_sqlite_ledger_rejects_a_conflicting_replay_without_replacing_the_row(
    sqlite_store: SqliteBrainStore,
) -> None:
    """One owner operation cannot be rebound to a different canonical request digest."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    conflicting = _record(
        request=_request(operation_id=original.request.operation_id, confidence=0.9),
    )

    with pytest.raises(BrainValidationError, match="conflicts with its original request"):
        await sqlite_store.create_or_get_consolidation_run(conflicting)

    assert (
        await sqlite_store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == original
    )


@pytest.mark.asyncio
async def test_sqlite_ledger_updates_only_mutable_public_state(
    sqlite_store: SqliteBrainStore,
) -> None:
    """A run state advances, but changing its durable owner identity is rejected."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    advanced = original.with_run(original.run.model_copy(update={"status": "running"}))
    await sqlite_store.update_consolidation_run(advanced)
    mismatched_owner = replace(advanced, project_id="project-b")

    with pytest.raises(BrainValidationError, match="immutable ledger identity"):
        await sqlite_store.update_consolidation_run(mismatched_owner)

    assert (
        await sqlite_store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == advanced
    )


@pytest.mark.asyncio
async def test_sqlite_ledger_round_trips_the_validated_activity_lifecycle(
    sqlite_store: SqliteBrainStore,
) -> None:
    """The owner-bound run JSON retains every planned slot and its monotonic state."""
    original = _record()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=original.run.run_id,
        tenant_id=original.tenant_id,
        project_id=original.project_id,
        plan_digest=original.run.request_digest,
        snapshot_id=uuid4(),
    )
    planned = original.with_run(original.run.model_copy(update={"lifecycle": lifecycle}))
    await sqlite_store.create_or_get_consolidation_run(planned)

    advanced = planned.with_run(
        planned.run.model_copy(update={"lifecycle": lifecycle.start_activity("quality")})
    )
    await sqlite_store.update_consolidation_run(advanced)

    assert (
        await sqlite_store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == advanced
    )


def test_stored_run_rejects_lifecycle_receipt_rewrite_or_foreign_owner() -> None:
    """A caller cannot delete a durable start receipt or bind it to another project."""
    original = _record()
    lifecycle = ConsolidationRunLifecycle.planned(
        run_id=original.run.run_id,
        tenant_id=original.tenant_id,
        project_id=original.project_id,
        plan_digest=original.run.request_digest,
        snapshot_id=uuid4(),
    )
    planned = original.with_run(original.run.model_copy(update={"lifecycle": lifecycle}))
    started = planned.with_run(
        planned.run.model_copy(update={"lifecycle": lifecycle.start_activity("grouping")})
    )

    with pytest.raises(BrainValidationError, match="cannot discard or rewrite"):
        _ = started.with_run(started.run.model_copy(update={"lifecycle": lifecycle}))
    with pytest.raises(BrainValidationError, match="does not match its durable owner"):
        _ = replace(
            planned,
            run=planned.run.model_copy(
                update={"lifecycle": lifecycle.model_copy(update={"project_id": "project-b"})}
            ),
        )


@pytest.mark.asyncio
async def test_sqlite_dispatch_claim_is_exclusive_then_recoverable_after_expiry(
    sqlite_store: SqliteBrainStore,
) -> None:
    """One private dispatch lease blocks peers but cannot permanently strand a run."""
    original = _record()
    pending = original.with_run(original.run.model_copy(update={"status": "dispatch_pending"}))
    await sqlite_store.create_or_get_consolidation_run(pending)

    first_claim = await sqlite_store.claim_consolidation_dispatch(pending)
    second_claim = await sqlite_store.claim_consolidation_dispatch(pending)
    with sqlite_store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE consolidation_runs SET dispatch_claim_expires_at = 0 WHERE run_id = ?",
            (str(pending.run.run_id),),
        )
    recovered_claim = await sqlite_store.claim_consolidation_dispatch(pending)
    running = pending.with_run(pending.run.model_copy(update={"status": "running"}))

    assert first_claim is not None
    assert second_claim is None
    assert recovered_claim is not None and recovered_claim != first_claim
    assert await sqlite_store.update_claimed_consolidation_run(running, claim_id=recovered_claim)
    assert (
        await sqlite_store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == running
    )


@pytest.mark.asyncio
async def test_sqlite_ledger_rejects_raw_identity_divergence_on_read(
    sqlite_store: SqliteBrainStore,
) -> None:
    """The scalar ledger identity must agree with the validated public run payload."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    with sqlite_store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE consolidation_runs SET status = ? WHERE run_id = ?",
            ("failed", str(original.run.run_id)),
        )

    with pytest.raises(BrainValidationError, match="identity is malformed"):
        await sqlite_store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )


@pytest.mark.asyncio
async def test_sqlite_snapshot_append_readback_and_foreign_owner_fencing(
    sqlite_store: SqliteBrainStore,
) -> None:
    """A full closed snapshot round-trips only to the verified run owner."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    snapshot = _snapshot(original)

    created = await sqlite_store.create_or_get_consolidation_evidence_snapshot(
        run=original,
        snapshot=snapshot,
    )
    replay = await sqlite_store.create_or_get_consolidation_evidence_snapshot(
        run=original,
        snapshot=snapshot,
    )
    readback = await sqlite_store.get_consolidation_evidence_snapshot(
        tenant_id=original.tenant_id,
        user_id=original.user_id,
        project_id=original.project_id,
        run_id=original.run.run_id,
    )
    foreign = await sqlite_store.get_consolidation_evidence_snapshot(
        tenant_id=original.tenant_id,
        user_id="user-b",
        project_id=original.project_id,
        run_id=original.run.run_id,
    )

    assert created == replay == readback == snapshot
    assert foreign is None
    assert readback is not None
    assert readback.entries[0].evidence_ref.kind == "brain_synapse"


@pytest.mark.asyncio
async def test_sqlite_snapshot_rejects_conflict_and_owner_or_run_divergence(
    sqlite_store: SqliteBrainStore,
) -> None:
    """Snapshots neither replace an existing run capability nor rebind durable identity."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    snapshot = _snapshot(original)
    await sqlite_store.create_or_get_consolidation_evidence_snapshot(
        run=original, snapshot=snapshot
    )

    with pytest.raises(BrainValidationError, match="conflicts with its immutable original"):
        await sqlite_store.create_or_get_consolidation_evidence_snapshot(
            run=original,
            snapshot=_snapshot(original),
        )

    for invalid in (
        _snapshot(original, run_id=uuid4()),
        _snapshot(original, tenant_id="tenant-b"),
        _snapshot(original, project_id="project-b"),
        _snapshot(original, request_digest="f" * 64),
    ):
        with pytest.raises(BrainValidationError, match="snapshot (run|identity)"):
            await sqlite_store.create_or_get_consolidation_evidence_snapshot(
                run=original,
                snapshot=invalid,
            )

    assert (
        await sqlite_store.get_consolidation_evidence_snapshot(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        == snapshot
    )


@pytest.mark.asyncio
async def test_sqlite_snapshot_rejects_each_forged_same_tenant_parent_envelope(
    sqlite_store: SqliteBrainStore,
) -> None:
    """The actual parent row, not caller scalars, owns every snapshot identity field."""
    originals_and_forged: list[tuple[StoredConsolidationRun, StoredConsolidationRun]] = []
    user_original = _record()
    originals_and_forged.append((user_original, replace(user_original, user_id="user-b")))
    project_original = _record()
    originals_and_forged.append(
        (project_original, replace(project_original, project_id="project-b"))
    )
    digest_original = _record()
    forged_request = _request(operation_id=digest_original.request.operation_id, confidence=0.9)
    digest_forged = replace(
        digest_original,
        request=forged_request,
        run=digest_original.run.model_copy(
            update={"request_digest": forged_request.canonical_digest()}
        ),
    )
    originals_and_forged.append((digest_original, digest_forged))

    for original, forged in originals_and_forged:
        await sqlite_store.create_or_get_consolidation_run(original)

        with pytest.raises(BrainValidationError, match="durable parent identity"):
            await sqlite_store.create_or_get_consolidation_evidence_snapshot(
                run=forged,
                snapshot=_snapshot(forged),
            )

        assert (
            await sqlite_store.get_consolidation_evidence_snapshot(
                tenant_id=original.tenant_id,
                user_id=original.user_id,
                project_id=original.project_id,
                run_id=original.run.run_id,
            )
            is None
        )


@pytest.mark.asyncio
async def test_sqlite_snapshot_is_append_only_at_the_durable_boundary(
    sqlite_store: SqliteBrainStore,
) -> None:
    """SQLite rejects direct replacement or deletion even beneath the storage API."""
    original = _record()
    await sqlite_store.create_or_get_consolidation_run(original)
    snapshot = _snapshot(original)
    await sqlite_store.create_or_get_consolidation_evidence_snapshot(
        run=original, snapshot=snapshot
    )

    with sqlite_store.get_sqlite_connection() as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                "UPDATE consolidation_evidence_snapshots SET snapshot_id = ? WHERE run_id = ?",
                (str(uuid4()), str(original.run.run_id)),
            )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                "DELETE FROM consolidation_evidence_snapshots WHERE run_id = ?",
                (str(original.run.run_id),),
            )
