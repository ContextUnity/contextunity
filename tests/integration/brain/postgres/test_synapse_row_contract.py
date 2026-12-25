"""Live PostgreSQL synapse query-row contract scenarios."""

from __future__ import annotations

import pytest
from contextunity.brain.core.exceptions import SynapseDataContractError
from contextunity.brain.storage.synapse_row_contract import SYNAPSE_QUERY_FIELDS, validate_synapse_query_row
from psycopg import AsyncConnection, errors, sql

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_query_rejects_raw_nonobject_metadata_without_omitting_the_row(
    brain_test_dsn: str,
) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        recorded = await store.record_synapse(
            tenant_id="tenant-a",
            agent_id="agent-a",
            action_type="tool_call",
            action_data={"tool": "search"},
            metadata={"source": "test"},
            client_id="client-a",
        )
        row = (await store.query_synapses(tenant_id="tenant-a", min_q=0.0))[0]
        assert set(row) == set(SYNAPSE_QUERY_FIELDS)

        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute("ALTER TABLE synapses DROP CONSTRAINT synapses_metadata_check")
            _ = await admin.execute("UPDATE synapses SET metadata = '[]'::jsonb WHERE id = %s", (recorded["id"],))
            result = await admin.execute("SELECT metadata::text FROM synapses WHERE id = %s", (recorded["id"],))
            assert await result.fetchone() == ("[]",)
        finally:
            await admin.close()

        with pytest.raises(SynapseDataContractError, match="metadata must be a JSON object"):
            await store.query_synapses(tenant_id="tenant-a", min_q=0.0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prepare", "mutation", "field", "expected", "message"),
    (
        (
            "ALTER TABLE synapses ALTER COLUMN agent_id TYPE integer USING 7",
            "SELECT 1",
            "agent_id",
            "7",
            "agent_id must be a string|operator does not exist",
        ),
        (
            "ALTER TABLE synapses ALTER COLUMN created_at DROP DEFAULT; "
            "ALTER TABLE synapses ALTER COLUMN created_at TYPE text USING 'not-a-timestamp'",
            "SELECT 1",
            "created_at",
            "not-a-timestamp",
            "created_at must be an offset timestamp",
        ),
        ("SELECT 1", "UPDATE synapses SET q_action = 'NaN'", "q_action", "NaN", "finite Q-value"),
        (
            "ALTER TABLE synapses DROP CONSTRAINT synapses_action_data_check",
            "UPDATE synapses SET action_data = '[]'::jsonb",
            "action_data",
            "[]",
            "action_data must be a JSON object",
        ),
        (
            "ALTER TABLE synapses DROP CONSTRAINT synapses_metadata_check",
            "UPDATE synapses SET metadata = '[]'::jsonb",
            "metadata",
            "[]",
            "metadata must be a JSON object",
        ),
    ),
)
async def test_postgres_query_rejects_raw_durable_synapse_corruption(
    brain_test_dsn: str,
    prepare: str,
    mutation: str,
    field: str,
    expected: str,
    message: str,
) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        recorded = await store.record_synapse(tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call")
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            _ = await admin.execute(prepare.encode())
            _ = await admin.execute(mutation.encode())
            raw_value_query = sql.SQL("SELECT {}::text FROM synapses WHERE id::text = %s").format(sql.Identifier(field))
            result = await admin.execute(raw_value_query, (recorded["id"],))
            assert await result.fetchone() == (expected,)

            if field == "q_action":
                from contextunity.brain.storage.postgres.store.helpers import fetch_all_normalized

                async with await store.tenant_connection("tenant-a") as connection:
                    rows = await fetch_all_normalized(
                        connection,
                        "SELECT id, agent_id, graph_name, graph_run_id, node_id, node_name, "
                        "action_type, action_data, action_data_ref, context_summary, "
                        "thought_trace_ref, content_hash, client_id, node_role, fault_class, status, "
                        "q_action, q_hypothesis, q_relevance, q_composite, scope_path::text, "
                        "metadata, created_at, updated_at FROM synapses WHERE tenant_id = %(tenant_id)s",
                        {"tenant_id": "tenant-a"},
                    )
                with pytest.raises(SynapseDataContractError, match=message):
                    validate_synapse_query_row(rows[0])
            else:
                with pytest.raises((SynapseDataContractError, errors.UndefinedFunction), match=message):
                    await store.query_synapses(tenant_id="tenant-a", min_q=0.0)

            result = await admin.execute(raw_value_query, (recorded["id"],))
            assert await result.fetchone() == (expected,)
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_postgres_rejects_raw_invalid_synapse_uuid_without_rewriting_the_row(
    brain_test_dsn: str,
) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        recorded = await store.record_synapse(tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call")
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
            with pytest.raises(errors.InvalidTextRepresentation, match="invalid input syntax for type uuid"):
                await admin.execute("UPDATE synapses SET id = 'not-a-uuid'")
            result = await admin.execute("SELECT id::text FROM synapses")
            assert await result.fetchone() == (recorded["id"],)
        finally:
            await admin.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", (False, True))
async def test_postgres_query_contract_rejects_missing_or_extra_projection(brain_test_dsn: str, extra: bool) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        await store.record_synapse(tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call")
        row = dict((await store.query_synapses(tenant_id="tenant-a", min_q=0.0))[0])
        if extra:
            row["unexpected"] = "value"
        else:
            del row["metadata"]
        with pytest.raises(SynapseDataContractError, match="key set"):
            validate_synapse_query_row(row)
