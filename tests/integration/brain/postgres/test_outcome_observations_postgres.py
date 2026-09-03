"""PostgreSQL parity for fail-closed malformed durable-Q outcome resolution."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.core.exceptions import SynapseDataContractError
from contextunity.brain.payloads.outcomes import OutcomeObservationPayload
from psycopg import AsyncConnection, sql
from psycopg.types.json import Jsonb

from services.brain.tests._outcome_observation_support import (
    DURABLE_Q_CORRUPTIONS,
    DurableQField,
    OutcomeObservationWire,
    terminal_trace_fixture,
)
from tests.integration.brain.postgres.support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _payload(**overrides: object) -> OutcomeObservationWire:
    values: OutcomeObservationWire = {
        "trace_id": str(uuid4()),
        "graph_run_id": str(uuid4()),
        "verdict_digest": "a" * 64,
        "observation_kind": "verified_success",
        "source_authority": "operator_review/v1",
        "source_ref": "review:change-123",
        "occurred_at": "2026-07-20T00:00:00Z",
        "idempotency_key": "outcome-1",
    }
    values.update(overrides)
    return values


async def _corrupt_durable_q(
    connection: AsyncConnection,
    *,
    q_field: DurableQField,
    corruption_kind: str,
    malformed_value: object,
    synapse_id: object,
) -> None:
    field = sql.Identifier(q_field)
    if corruption_kind == "malformed-string":
        _ = await connection.execute("ALTER TABLE synapses DROP COLUMN q_composite")
        _ = await connection.execute(
            sql.SQL("ALTER TABLE synapses ALTER COLUMN {} TYPE TEXT USING {}::TEXT").format(field, field)
        )
    _ = await connection.execute(
        sql.SQL("UPDATE synapses SET {} = %s WHERE id = %s").format(field),
        (malformed_value, synapse_id),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tenant", "observation_kind", "fault_class", "terminal_status", "terminal_reason"),
    (
        ("tenant-a", "verified_success", None, "succeeded", "verified_success"),
        ("tenant-a", "neutral", "agent_fault", "succeeded", "verified_success"),
        ("_test", "verified_success", None, "succeeded", "verified_success"),
        ("tenant-a", "verified_failure", "infra_fault", "failed", "failed"),
    ),
    ids=(
        "eligible-verified-success",
        "ineligible-neutral",
        "ineligible-non-trainable",
        "ineligible-verified-failure-not-agent-fault",
    ),
)
@pytest.mark.parametrize(
    ("q_field", "corruption_kind", "malformed_value"),
    DURABLE_Q_CORRUPTIONS,
    ids=[f"{field}-{kind}" for field, kind, _ in DURABLE_Q_CORRUPTIONS],
)
async def test_postgres_outcome_resolver_rejects_malformed_durable_q_without_effect(
    brain_test_dsn: str,
    tenant: str,
    observation_kind: str,
    fault_class: str | None,
    terminal_status: str,
    terminal_reason: str,
    q_field: DurableQField,
    corruption_kind: str,
    malformed_value: object,
) -> None:
    schema = f"outcome_q_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        run_id, trace_id = str(uuid4()), str(uuid4())
        valid = await store.record_synapse(
            tenant_id=tenant,
            agent_id="agent-a",
            action_type="node_execution",
            graph_run_id=run_id,
        )
        malformed = await store.record_synapse(
            tenant_id=tenant,
            agent_id="agent-b",
            action_type="node_execution",
            graph_run_id=run_id,
        )
        digest = "f" * 64
        fixture = terminal_trace_fixture(
            trace_id=trace_id,
            tenant_id=tenant,
            graph_run_id=run_id,
            verdict_digest=digest,
            attribution_candidates=[str(valid["id"]), str(malformed["id"])],
            fault_class=fault_class,
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
        )
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute(
                """
                INSERT INTO execution_traces
                    (id, tenant_id, agent_id, graph_name, graph_run_id, payload_digest,
                     terminal_status, terminal_reason, trace_schema_version, final_verdict)
                VALUES
                    (%(id)s, %(tenant_id)s, %(agent_id)s, %(graph_name)s, %(graph_run_id)s,
                     %(payload_digest)s, %(terminal_status)s, %(terminal_reason)s,
                     %(trace_schema_version)s, %(final_verdict)s)
                """,
                {
                    "id": fixture["trace_id"],
                    "tenant_id": fixture["tenant_id"],
                    "agent_id": fixture["agent_id"],
                    "graph_name": fixture["graph_name"],
                    "graph_run_id": fixture["graph_run_id"],
                    "payload_digest": fixture["payload_digest"],
                    "terminal_status": fixture["terminal_status"],
                    "terminal_reason": fixture["terminal_reason"],
                    "trace_schema_version": fixture["trace_schema_version"],
                    "final_verdict": Jsonb(fixture["final_verdict"]),
                },
            )
            await _corrupt_durable_q(
                admin,
                q_field=q_field,
                corruption_kind=corruption_kind,
                malformed_value=malformed_value,
                synapse_id=malformed["id"],
            )
            before_valid = await (
                await admin.execute("SELECT row(synapses.*)::text FROM synapses WHERE id = %s", (valid["id"],))
            ).fetchone()
            before_malformed = await (
                await admin.execute(
                    "SELECT row(synapses.*)::text FROM synapses WHERE id = %s",
                    (malformed["id"],),
                )
            ).fetchone()
        finally:
            await admin.close()

        with pytest.raises(SynapseDataContractError, match=rf"{q_field} must be a finite Q-value"):
            await store.resolve_outcome_observation(
                tenant_id=tenant,
                observation=OutcomeObservationPayload.model_validate(
                    _payload(
                        trace_id=trace_id,
                        graph_run_id=run_id,
                        verdict_digest=digest,
                        observation_kind=observation_kind,
                        source_ref="review:malformed-q",
                        idempotency_key="outcome-malformed-q",
                    )
                ),
                policy_version="contextunity.outcome-resolution/v1",
            )

        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            after_valid = await (
                await admin.execute("SELECT row(synapses.*)::text FROM synapses WHERE id = %s", (valid["id"],))
            ).fetchone()
            after_malformed = await (
                await admin.execute(
                    "SELECT row(synapses.*)::text FROM synapses WHERE id = %s",
                    (malformed["id"],),
                )
            ).fetchone()
            observations = await (await admin.execute("SELECT COUNT(*) FROM outcome_observations")).fetchone()
            effects = await (await admin.execute("SELECT COUNT(*) FROM outcome_synapse_effects")).fetchone()
        finally:
            await admin.close()

        assert after_valid == before_valid
        assert after_malformed == before_malformed
        assert observations == (0,)
        assert effects == (0,)
