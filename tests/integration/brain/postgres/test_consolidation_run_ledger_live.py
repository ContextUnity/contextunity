"""Live PostgreSQL/RLS parity for Brain-owned consolidation run ledgers."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.core.consolidation import (
    ConsolidationEvidenceSnapshot,
    ConsolidationRequest,
    ConsolidationRun,
)
from psycopg.errors import InsufficientPrivilege

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _request(*, operation_id: UUID | None = None, confidence: float = 0.5) -> ConsolidationRequest:
    """Build one closed public request for a durable-run assertion."""
    return ConsolidationRequest.model_validate(
        {
            "operation_id": operation_id or uuid4(),
            "scope": {"mode": "tenant"},
            "submitted_confidence": confidence,
        }
    )


def _record(*, request: ConsolidationRequest | None = None) -> StoredConsolidationRun:
    """Build a Brain-owned record without any Worker-owned state."""
    request = request or _request()
    return StoredConsolidationRun(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=request,
        run=ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request.canonical_digest(),
            status="planned",
            scope=request.scope,
        ),
    )


def _snapshot(record: StoredConsolidationRun) -> ConsolidationEvidenceSnapshot:
    """Build one immutable Brain-produced analysis capability."""
    return ConsolidationEvidenceSnapshot.model_validate(
        {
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
    )


@pytest.mark.asyncio
async def test_postgres_ledger_keeps_owner_replay_conflict_and_update_boundaries(
    brain_test_dsn: str,
) -> None:
    """PostgreSQL preserves the same durable identity and hides foreign owner reads."""
    original = _record()
    schema = f"consolidation_ledger_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=1) as store:
        created = await store.create_or_get_consolidation_run(original)
        replay = await store.create_or_get_consolidation_run(_record(request=original.request))
        foreign = await store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id="user-b",
            project_id=original.project_id,
            run_id=original.run.run_id,
        )
        conflicting = _record(
            request=_request(operation_id=original.request.operation_id, confidence=0.9),
        )

        with pytest.raises(BrainValidationError, match="conflicts with its original request"):
            await store.create_or_get_consolidation_run(conflicting)

        advanced = original.with_run(original.run.model_copy(update={"status": "running"}))
        await store.update_consolidation_run(advanced)
        with pytest.raises(BrainValidationError, match="immutable ledger identity"):
            await store.update_consolidation_run(replace(advanced, project_id="project-b"))

        restored = await store.get_consolidation_run(
            tenant_id=original.tenant_id,
            user_id=original.user_id,
            project_id=original.project_id,
            run_id=original.run.run_id,
        )

    assert created == original
    assert replay == original
    assert foreign is None
    assert restored == advanced


@pytest.mark.asyncio
async def test_postgres_snapshot_uses_persisted_parent_and_is_rls_append_only(
    brain_test_dsn: str,
) -> None:
    """A same-tenant forged envelope cannot rebind the parent; RLS rows are append-only."""
    original = _record()
    forged_request = _request(operation_id=original.request.operation_id, confidence=0.9)
    forged_envelopes = (
        replace(original, user_id="user-b"),
        replace(original, project_id="project-b"),
        replace(
            original,
            request=forged_request,
            run=original.run.model_copy(update={"request_digest": forged_request.canonical_digest()}),
        ),
    )
    schema = f"consolidation_snapshot_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=1) as store:
        await store.create_or_get_consolidation_run(original)
        for forged in forged_envelopes:
            with pytest.raises(BrainValidationError, match="durable parent identity"):
                await store.create_or_get_consolidation_evidence_snapshot(
                    run=forged,
                    snapshot=_snapshot(forged),
                )

        snapshot = _snapshot(original)
        assert (
            await store.create_or_get_consolidation_evidence_snapshot(
                run=original,
                snapshot=snapshot,
            )
            == snapshot
        )

        async with await store.tenant_connection("tenant-b", "user-a") as connection:
            count = await (await connection.execute("SELECT count(*) FROM consolidation_evidence_snapshots")).fetchone()
        assert count == (0,)

        async with await store.tenant_connection(original.tenant_id, original.user_id) as connection:
            with pytest.raises(InsufficientPrivilege):
                await connection.execute("UPDATE consolidation_evidence_snapshots SET snapshot_id = snapshot_id")
        async with await store.tenant_connection(original.tenant_id, original.user_id) as connection:
            with pytest.raises(InsufficientPrivilege):
                await connection.execute("DELETE FROM consolidation_evidence_snapshots")
