"""Real Brain RPC tests for SQLite-backed service Engram operation receipts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import contextunit_pb2
from contextunity.core.engram_operations import (
    GetEngramOperationReceiptRequest,
    decode_finalize_engram_consolidation_request,
    encode_finalize_engram_consolidation_request,
)
from contextunity.core.engram_sources import EngramSourceEligibilityRequest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchScope

from services.brain.tests.engram_evidence_test_support import TENANT_ID
from tests.integration_inproc.brain.engram_operation_support import (
    PROJECT_AUDIENCE,
    PROJECT_ID,
    PROJECT_SCOPE_PATH,
    TENANT_AUDIENCE,
    attempt_request,
    commit_request,
    engram_operation_harness,
    grant_sources,
    no_change_request,
    owned_engram,
    selection_request,
    service_client,
    set_tenant_authority,
    shared_source,
)
from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _count_engrams(
    store: SqliteBrainStore, owner_kind: str, *, tenant_id: str | None = None, owner_id: str | None = None
) -> int:
    """Count Engrams of one owner kind; an omitted tenant or owner counts every one."""
    with store.get_sqlite_connection() as db:
        rows = db.execute(
            "SELECT engram_id FROM engrams WHERE owner_kind=? "
            "AND tenant_id=coalesce(?, tenant_id) AND owner_id=coalesce(?, owner_id)",
            (owner_kind, tenant_id, owner_id),
        ).fetchall()
    return len(rows)


async def _grant_tenant_source(harness: BrainHarness) -> None:
    await set_tenant_authority(harness)
    await grant_sources(harness, TENANT_AUDIENCE, await shared_source(harness))


async def test_tenant_eligibility_requires_a_granted_source_and_a_service_principal() -> None:
    request = EngramSourceEligibilityRequest(audience=TENANT_AUDIENCE)
    async with engram_operation_harness() as harness:
        source = await shared_source(harness)
        await set_tenant_authority(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            before_grant = await client.check_engram_source_eligibility(request)
            await grant_sources(harness, TENANT_AUDIENCE, source)
            after_grant = await client.check_engram_source_eligibility(request)
            selection = await client.select_engram_sources(selection_request(TENANT_AUDIENCE))
            assert len(selection.cells) == 1
            assert selection.edges == ()
        async with harness.client(permissions=(Permissions.BRAIN_READ,), project_id=PROJECT_ID) as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.check_engram_source_eligibility(request)
        assert _count_engrams(harness.storage, "tenant") == 0

    assert before_grant.eligible is False
    assert after_grant.eligible is True


async def test_tenant_receipt_no_change_replays_and_rejects_a_conflicting_digest() -> None:
    operation_id = uuid4()
    async with engram_operation_harness() as harness:
        await _grant_tenant_source(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(TENANT_AUDIENCE))
            assert len(selection.cells) == 1
            assert selection.edges == ()
            attempt = attempt_request(operation_id, selection)
            reserved = await client.record_engram_operation_attempt(attempt)
            assert await client.record_engram_operation_attempt(attempt) == reserved
            assert reserved.status == "running"
            assert reserved.actor_audit.kind == "service"

            finish = no_change_request(operation_id, selection)
            finished = await client.finalize_engram_consolidation(finish)
            assert finished.status == "no_change"
            assert await client.finalize_engram_consolidation(finish) == finished
            receipt = GetEngramOperationReceiptRequest(operation_id=operation_id, audience=TENANT_AUDIENCE)
            assert await client.get_engram_operation_receipt(receipt) == finished
            with pytest.raises(PlatformServiceError):
                await client.record_engram_operation_attempt(
                    attempt_request(operation_id, selection, input_digest="b" * 64)
                )
        async with harness.client(permissions=(Permissions.BRAIN_READ,), project_id=PROJECT_ID) as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.get_engram_operation_receipt(receipt)
        assert _count_engrams(harness.storage, "tenant") == 0


async def test_tenant_receipt_reports_a_stale_running_attempt_as_interrupted() -> None:
    operation_id = uuid4()
    stale_since = (datetime.now(UTC) - timedelta(seconds=301)).isoformat(timespec="microseconds")
    async with engram_operation_harness() as harness:
        await _grant_tenant_source(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(TENANT_AUDIENCE))
            prior = attempt_request(uuid4(), selection)
            await client.record_engram_operation_attempt(prior)
            await client.record_engram_operation_attempt(prior)
            finished = await client.finalize_engram_consolidation(no_change_request(prior.operation_id, selection))
            prior_receipt = GetEngramOperationReceiptRequest(operation_id=prior.operation_id, audience=TENANT_AUDIENCE)
            assert await client.get_engram_operation_receipt(prior_receipt) == finished
            await client.record_engram_operation_attempt(attempt_request(operation_id, selection))
            with harness.storage.get_sqlite_connection() as db:
                db.execute(
                    "UPDATE engram_operations SET last_attempt_at=? "
                    "WHERE tenant_id=? AND owner_kind='tenant' AND owner_id=? AND operation_id=?",
                    (stale_since, TENANT_ID, TENANT_ID, str(operation_id)),
                )
            stale = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=operation_id, audience=TENANT_AUDIENCE)
            )
        assert _count_engrams(harness.storage, "tenant") == 0
    assert stale.status == "interrupted"


async def test_tenant_receipt_reads_fail_closed_for_missing_operations_and_user_tokens() -> None:
    operation_id = uuid4()
    async with engram_operation_harness() as harness:
        await _grant_tenant_source(harness)
        async with service_client(harness, TENANT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(TENANT_AUDIENCE))
            await client.record_engram_operation_attempt(attempt_request(operation_id, selection))
            with pytest.raises(PlatformServiceError) as missing:
                await client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=uuid4(), audience=TENANT_AUDIENCE)
                )
        async with harness.client(permissions=(Permissions.BRAIN_READ,), project_id=PROJECT_ID) as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=operation_id, audience=TENANT_AUDIENCE)
                )
        assert _count_engrams(harness.storage, "tenant") == 0
    assert missing.value.details.get("upstream_error_code") == "BRAIN_ENGRAM_OPERATION_NOT_FOUND"


async def test_project_commit_is_atomic_replayable_and_persists_exact_scope_after_restart(tmp_path: Path) -> None:
    db_path = str(tmp_path / "project-commit.sqlite3")
    operation_id = uuid4()
    async with engram_operation_harness(SqliteBrainStore(db_path=db_path, vector_dim=8)) as harness:
        source = await shared_source(harness, PROJECT_SCOPE_PATH)
        await grant_sources(harness, PROJECT_AUDIENCE, source)
        async with service_client(harness, PROJECT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(PROJECT_AUDIENCE))
            await client.record_engram_operation_attempt(attempt_request(operation_id, selection))
            commit = commit_request(operation_id, selection, source.cell_id, markdown="# Project runbook")
            result = await client.finalize_engram_consolidation(commit)
            assert await client.finalize_engram_consolidation(commit) == result
        assert result.status == "committed"
        assert result.engram_id is not None
        assert result.outcome_revision == 1
        record = await owned_engram(harness, PROJECT_AUDIENCE, result.engram_id)
        assert record is not None
        assert record.provenance.scope == SearchScope(mode="exact", path=PROJECT_SCOPE_PATH)

    async with engram_operation_harness(SqliteBrainStore(db_path=db_path, vector_dim=8)) as restarted:
        async with service_client(restarted, PROJECT_AUDIENCE) as client:
            persisted = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=operation_id, audience=PROJECT_AUDIENCE)
            )
        assert persisted == result
        assert _count_engrams(restarted.storage, "project", tenant_id=TENANT_ID, owner_id=PROJECT_ID) == 1


async def test_project_commit_request_round_trips_through_the_wire_codec() -> None:
    async with engram_operation_harness() as harness:
        source = await shared_source(harness, PROJECT_SCOPE_PATH)
        await grant_sources(harness, PROJECT_AUDIENCE, source)
        async with service_client(harness, PROJECT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(PROJECT_AUDIENCE))
    commit = commit_request(uuid4(), selection, source.cell_id, markdown="# Project runbook")
    wire = ContextUnit(payload=encode_finalize_engram_consolidation_request(commit)).to_protobuf(contextunit_pb2)
    assert decode_finalize_engram_consolidation_request(ContextUnit.from_protobuf(wire).payload) == commit


async def test_project_commit_rejects_source_visibility_change_without_canonical_write() -> None:
    operation_id = uuid4()
    async with engram_operation_harness() as harness:
        source = await shared_source(harness)
        await grant_sources(harness, PROJECT_AUDIENCE, source)
        async with service_client(harness, PROJECT_AUDIENCE) as client:
            selection = await client.select_engram_sources(selection_request(PROJECT_AUDIENCE))
            await client.record_engram_operation_attempt(attempt_request(operation_id, selection))
            with harness.storage.get_sqlite_connection() as db:
                db.execute(
                    "UPDATE cell_sources SET visibility='user' WHERE tenant_id=? AND source_id=?",
                    (TENANT_ID, str(source.source_id)),
                )
            with pytest.raises(PlatformServiceError):
                await client.finalize_engram_consolidation(
                    commit_request(operation_id, selection, source.cell_id, markdown="# Must not commit")
                )
        with harness.storage.get_sqlite_connection() as db:
            [operation] = db.execute(
                "SELECT status FROM engram_operations WHERE operation_id=?", (str(operation_id),)
            ).fetchall()
        assert _count_engrams(harness.storage, "project") == 0
    assert operation["status"] == "running"
