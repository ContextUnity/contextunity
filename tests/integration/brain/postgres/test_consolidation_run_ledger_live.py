"""Live PostgreSQL/RLS parity for Brain-owned consolidation run ledgers."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
from psycopg.errors import CheckViolation, InsufficientPrivilege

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
@pytest.mark.parametrize("release_claim", (False, True), ids=("retain", "release"))
async def test_postgres_claimed_ledger_update_serializes_run_json_and_preserves_fence(
    brain_test_dsn: str, *, release_claim: bool
) -> None:
    """Claimed dispatch updates persist JSON and retain or release only their own lease."""
    original = _record()
    pending = original.with_run(original.run.model_copy(update={"status": "dispatch_pending"}))
    schema = f"consolidation_claimed_update_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=1) as store:
        created = await store.create_or_get_consolidation_run(pending)
        claim_id = await store.claim_consolidation_dispatch(created)
        assert claim_id is not None
        running = created.with_run(created.run.model_copy(update={"status": "running"}))

        assert await store.update_claimed_consolidation_run(running, claim_id=claim_id, release_claim=release_claim)
        restored = await store.get_consolidation_run(
            tenant_id=running.tenant_id,
            user_id=running.user_id,
            project_id=running.project_id,
            run_id=running.run.run_id,
        )

        assert restored == running
        if release_claim:
            assert not await store.renew_consolidation_claim(running, claim_id=claim_id)
            assert await store.claim_consolidation_reconciliation(running) is not None
        else:
            assert await store.renew_consolidation_claim(running, claim_id=claim_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    (
        "claim-id-only",
        "expiry-only",
    ),
)
async def test_postgres_ledger_rejects_incomplete_dispatch_claim_pairs(brain_test_dsn: str, *, mutation: str) -> None:
    """The migrated ledger rejects either one-sided dispatch-lease mutation."""
    record = _record()
    schema = f"consolidation_claim_pair_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=1) as store:
        created = await store.create_or_get_consolidation_run(record)
        async with await store.tenant_connection(created.tenant_id, created.user_id) as connection:
            with pytest.raises(CheckViolation) as error:
                if mutation == "claim-id-only":
                    await connection.execute(
                        "UPDATE consolidation_runs SET dispatch_claim_id = %(claim_id)s WHERE run_id = %(run_id)s",
                        {"claim_id": str(uuid4()), "run_id": str(created.run.run_id)},
                    )
                else:
                    await connection.execute(
                        "UPDATE consolidation_runs SET dispatch_claim_expires_at = %(expires_at)s "
                        "WHERE run_id = %(run_id)s",
                        {"expires_at": datetime.now(UTC), "run_id": str(created.run.run_id)},
                    )

    assert error.value.sqlstate == "23514"
    assert error.value.diag.constraint_name == "consolidation_runs_dispatch_claim_pair_check"


@pytest.mark.asyncio
async def test_postgres_ledger_reclaims_expired_complete_claim_once_and_fences_live_claim(
    brain_test_dsn: str,
) -> None:
    """An expired complete lease recovers once; a live complete lease stays fenced."""
    expired = _record()
    expired = expired.with_run(expired.run.model_copy(update={"status": "dispatch_pending"}))
    retained = _record()
    retained = retained.with_run(retained.run.model_copy(update={"status": "dispatch_pending"}))
    schema = f"consolidation_claim_recovery_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema, pool_min_size=1, pool_max_size=2) as store:
        expired = await store.create_or_get_consolidation_run(expired)
        retained = await store.create_or_get_consolidation_run(retained)
        now = datetime.now(UTC)
        retained_claim_id = uuid4()
        async with await store.tenant_connection(expired.tenant_id, expired.user_id) as connection:
            await connection.execute(
                "UPDATE consolidation_runs SET dispatch_claim_id = %(claim_id)s, "
                "dispatch_claim_expires_at = %(expires_at)s WHERE run_id = %(run_id)s",
                {
                    "claim_id": str(uuid4()),
                    "expires_at": now - timedelta(seconds=1),
                    "run_id": str(expired.run.run_id),
                },
            )
            await connection.execute(
                "UPDATE consolidation_runs SET dispatch_claim_id = %(claim_id)s, "
                "dispatch_claim_expires_at = %(expires_at)s WHERE run_id = %(run_id)s",
                {
                    "claim_id": str(retained_claim_id),
                    "expires_at": now + timedelta(seconds=60),
                    "run_id": str(retained.run.run_id),
                },
            )

        claims = await asyncio.gather(
            store.claim_consolidation_dispatch(expired),
            store.claim_consolidation_dispatch(expired),
        )
        assert sum(claim is not None for claim in claims) == 1
        assert await store.claim_consolidation_dispatch(retained) is None
        async with await store.tenant_connection(retained.tenant_id, retained.user_id) as connection:
            row = await (
                await connection.execute(
                    "SELECT dispatch_claim_id, dispatch_claim_expires_at > %(now)s "
                    "FROM consolidation_runs WHERE run_id = %(run_id)s",
                    {"now": now, "run_id": str(retained.run.run_id)},
                )
            ).fetchone()

    assert row == (retained_claim_id, True)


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
