"""Live PostgreSQL proof for typed Engram operation receipts and RLS."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    FinishEngramConsolidation,
    RecordEngramOperationAttemptRequest,
)
from contextunity.core.engram_sources import SelectEngramSourcesReceipt
from psycopg import errors

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _selection(
    audience: ProjectEngramAudience | TenantEngramAudience,
) -> SelectEngramSourcesReceipt:
    now = datetime.now(UTC)
    return SelectEngramSourcesReceipt(
        audience=audience,
        accepted_at_start=now - timedelta(minutes=1),
        accepted_at_end=now + timedelta(minutes=1),
        tenant_authority_revision=1 if audience.kind == "tenant" else None,
    )


def _owner(
    audience: ProjectEngramAudience | TenantEngramAudience,
) -> EngramOwner:
    return EngramOwner.from_audience(
        audience,
        producer_project_id=audience.project_id if audience.kind == "project" else "publisher",
    )


def _record_request(
    audience: ProjectEngramAudience | TenantEngramAudience,
    *,
    operation_id: UUID | None = None,
    input_digest: str = "a" * 64,
) -> RecordEngramOperationAttemptRequest:
    return RecordEngramOperationAttemptRequest(
        operation_id=operation_id or uuid4(),
        audience=audience,
        input_digest_version=2,
        input_digest=input_digest,
        selection=_selection(audience),
        previous_engram_id=None,
        expected_revision=None,
        initiator_user_id=None,
    )


@pytest.mark.asyncio
async def test_postgres_receipt_replay_finish_and_owner_key_are_exact(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"receipt-owner-{uuid4().hex}"
    operation_id = uuid4()
    audience_a = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=f"project-a-{uuid4().hex}")
    audience_b = ProjectEngramAudience(kind="project", tenant_id=tenant_id, project_id=f"project-b-{uuid4().hex}")
    request_a = _record_request(audience_a, operation_id=operation_id)
    owner_a = _owner(audience_a)

    first = await postgres_store.record_engram_operation_attempt(owner=owner_a, request=request_a)
    replay = await postgres_store.record_engram_operation_attempt(owner=owner_a, request=request_a)
    assert replay == first
    assert first.status == "running"
    assert first.actor_audit.kind == "service"
    assert first.actor_audit.id == "contextunity.router"

    with pytest.raises(BrainValidationError, match="different input or source selection"):
        await postgres_store.record_engram_operation_attempt(
            owner=owner_a,
            request=_record_request(audience_a, operation_id=operation_id, input_digest="b" * 64),
        )

    owner_b = _owner(audience_b)
    request_b = _record_request(audience_b, operation_id=operation_id)
    receipt_b = await postgres_store.record_engram_operation_attempt(owner=owner_b, request=request_b)
    assert receipt_b.operation_id == operation_id
    assert receipt_b.audience == audience_b

    finish = FinishEngramConsolidation(
        action="finish",
        operation_id=operation_id,
        audience=audience_a,
        input_digest_version=2,
        input_digest=request_a.input_digest,
        selection=request_a.selection,
        status="no_change",
        failure_code="no_eligible_sources",
    )
    finished = await postgres_store.finish_engram_operation(owner=owner_a, request=finish)
    assert finished.status == "no_change"
    assert finished.failure_code == "no_eligible_sources"
    with pytest.raises(BrainValidationError, match="different input or source selection"):
        await postgres_store.get_engram_operation_receipt(
            owner=owner_a,
            operation_id=operation_id,
            audience=audience_a,
            expected_input_digest="c" * 64,
            expected_selection=request_a.selection,
        )
    assert (
        await postgres_store.get_engram_operation_receipt(
            owner=owner_a,
            operation_id=operation_id,
            audience=audience_a,
            expected_input_digest=request_a.input_digest,
            expected_selection=request_a.selection,
        )
    ) == finished

    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all_normalized(
            connection,
            """SELECT owner_user_id, producer_project_id, status FROM engram_operations
               WHERE tenant_id = %(tenant_id)s AND owner_kind = 'project'
                 AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s""",
            {
                "tenant_id": tenant_id,
                "owner_id": owner_a.id,
                "operation_id": str(operation_id),
            },
        )
    assert rows == [
        {
            "owner_user_id": None,
            "producer_project_id": owner_a.project_id,
            "status": "no_change",
        }
    ]


@pytest.mark.asyncio
async def test_postgres_get_ages_a_stale_running_receipt(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"receipt-stale-{uuid4().hex}"
    audience = TenantEngramAudience(kind="tenant", tenant_id=tenant_id)
    owner = _owner(audience)
    request = _record_request(audience)
    _ = await postgres_store.record_engram_operation_attempt(owner=owner, request=request)

    async with await postgres_store.tenant_connection(tenant_id) as connection:
        await connection.execute(
            """UPDATE engram_operations SET last_attempt_at = now() - interval '301 seconds'
               WHERE tenant_id = %(tenant_id)s AND owner_kind = 'tenant'
                 AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s""",
            {
                "tenant_id": tenant_id,
                "owner_id": owner.id,
                "operation_id": str(request.operation_id),
            },
        )

    stale = await postgres_store.get_engram_operation_receipt(
        owner=owner, operation_id=request.operation_id, audience=audience
    )
    assert stale is not None
    assert stale.status == "interrupted"
    assert stale.failure_code is None
    assert stale.first_attempt_at <= stale.last_attempt_at


@pytest.mark.asyncio
async def test_postgres_receipt_table_enforces_typed_owner_and_tenant_rls(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_a = f"receipt-rls-a-{uuid4().hex}"
    tenant_b = f"receipt-rls-b-{uuid4().hex}"
    audience = ProjectEngramAudience(kind="project", tenant_id=tenant_a, project_id=f"receipt-project-{uuid4().hex}")
    owner = _owner(audience)
    request = _record_request(audience)
    _ = await postgres_store.record_engram_operation_attempt(owner=owner, request=request)

    async with await postgres_store.tenant_connection(tenant_b) as connection:
        hidden = await fetch_all_normalized(
            connection,
            """SELECT operation_id::text AS operation_id FROM engram_operations
               WHERE tenant_id = %(tenant_id)s AND owner_kind = %(owner_kind)s
                 AND owner_id = %(owner_id)s AND operation_id = %(operation_id)s""",
            {
                "tenant_id": tenant_a,
                "owner_kind": owner.kind,
                "owner_id": owner.id,
                "operation_id": str(request.operation_id),
            },
        )
    assert hidden == []

    async with await postgres_store.tenant_connection(tenant_a) as connection:
        await connection.execute("SAVEPOINT receipt_cross_tenant_insert")
        cross_tenant_project = f"cross-tenant-project-{uuid4().hex}"
        with pytest.raises(errors.InsufficientPrivilege, match="row-level security"):
            await connection.execute(
                """INSERT INTO engram_operations (
                    tenant_id, owner_kind, owner_id, owner_user_id, producer_project_id,
                    operation_id, operation_kind, request_digest, input_digest_version,
                    selection_digest, actor_audit_kind, actor_audit_id, attempt_count,
                    first_attempt_at, last_attempt_at, status
                ) VALUES (
                    %(tenant_id)s, 'project', %(owner_id)s, NULL, %(producer_project_id)s,
                    %(operation_id)s, 'service_consolidation', %(request_digest)s, 2,
                    %(selection_digest)s, 'service', 'contextunity.router', 1, now(), now(), 'running'
                )""",
                {
                    "tenant_id": tenant_b,
                    "owner_id": cross_tenant_project,
                    "producer_project_id": cross_tenant_project,
                    "operation_id": str(uuid4()),
                    "request_digest": "c" * 64,
                    "selection_digest": "d" * 64,
                },
            )
        await connection.execute("ROLLBACK TO SAVEPOINT receipt_cross_tenant_insert")

    async with await postgres_store.admin_connection() as connection:
        rows = await fetch_all_normalized(
            connection,
            """SELECT attname AS column_name, attnotnull AS not_null
               FROM pg_attribute
               WHERE attrelid = 'engram_operations'::regclass AND attnum > 0
                 AND NOT attisdropped
               ORDER BY attnum""",
            {},
        )
        constraints = await fetch_all_normalized(
            connection,
            """SELECT pg_get_constraintdef(oid) AS definition
               FROM pg_constraint WHERE conrelid = 'engram_operations'::regclass
               ORDER BY contype, conname""",
            {},
        )
        rls = await fetch_all_normalized(
            connection,
            """SELECT relrowsecurity, relforcerowsecurity FROM pg_class
               WHERE oid = 'engram_operations'::regclass""",
            {},
        )
    assert [row["column_name"] for row in rows] == [
        "tenant_id",
        "owner_kind",
        "owner_id",
        "owner_user_id",
        "producer_project_id",
        "operation_id",
        "operation_kind",
        "request_digest",
        "input_digest_version",
        "selection_digest",
        "actor_audit_kind",
        "actor_audit_id",
        "attempt_count",
        "first_attempt_at",
        "last_attempt_at",
        "status",
        "failure_code",
        "engram_id",
        "outcome_revision",
        "output_digest",
    ]
    assert rows[3]["not_null"] is False
    assert rows[4]["not_null"] is True
    definitions = {
        " ".join(str(row["definition"]).lower().replace("::text", "").replace("(", "").replace(")", "").split())
        for row in constraints
    }
    assert "primary key tenant_id, owner_kind, owner_id, operation_id" in definitions
    assert any(
        "owner_kind = 'user' and owner_id = owner_user_id" in definition
        and "owner_kind = 'project' and owner_id = producer_project_id and owner_user_id is null" in definition
        and "owner_kind = 'tenant' and owner_id = tenant_id and owner_user_id is null" in definition
        for definition in definitions
    )
    assert rls == [{"relrowsecurity": True, "relforcerowsecurity": True}]
