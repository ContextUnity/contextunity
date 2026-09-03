"""Closed durable BrainSynapse query-row parity tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from psycopg import AsyncConnection, errors, sql
from services.brain.tests._outcome_observation_support import RawSynapseRow
from tests.integration.brain.postgres.support import migrated_postgres_store

from contextunity.brain.core.exceptions import SynapseDataContractError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.synapse_row_contract import (
    SYNAPSE_QUERY_FIELDS,
    require_finite_q,
    require_persisted_q_triplet,
    validate_synapse_query_row,
)


def _valid_row() -> RawSynapseRow:
    return {
        "id": "550e8400-e29b-41d4-a716-446655440000",
        "agent_id": "agent-a",
        "graph_name": None,
        "graph_run_id": None,
        "node_id": None,
        "node_name": None,
        "action_type": "tool_call",
        "action_data": {},
        "action_data_ref": None,
        "context_summary": None,
        "thought_trace_ref": None,
        "content_hash": None,
        "client_id": None,
        "node_role": "worker",
        "fault_class": None,
        "status": "active",
        "q_action": 0.5,
        "q_hypothesis": 0.5,
        "q_relevance": 0.5,
        "q_composite": 0.5,
        "scope_path": None,
        "metadata": {},
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


@pytest.mark.parametrize(
    ("field_name", "value"),
    (
        ("id", "not-a-uuid"),
        ("agent_id", 7),
        ("graph_name", 7),
        ("graph_run_id", 7),
        ("node_id", 7),
        ("node_name", 7),
        ("action_type", 7),
        ("action_data", []),
        ("action_data_ref", 7),
        ("context_summary", 7),
        ("thought_trace_ref", 7),
        ("content_hash", 7),
        ("client_id", 7),
        ("node_role", 7),
        ("fault_class", 7),
        ("status", 7),
        ("q_action", float("inf")),
        ("q_hypothesis", float("nan")),
        ("q_relevance", "0.5"),
        ("q_composite", 2.0),
        ("scope_path", 7),
        ("metadata", []),
        ("created_at", "not-a-timestamp"),
        ("updated_at", "2026-01-01T00:00:00"),
    ),
)
def test_synapse_query_contract_rejects_wrong_types_for_every_public_field(
    field_name: str, value: object
) -> None:
    row = _valid_row()
    row[field_name] = value

    with pytest.raises(SynapseDataContractError):
        validate_synapse_query_row(row)


def test_require_finite_q_matches_durable_row_validation() -> None:
    assert require_finite_q(0.5, "q_action") == 0.5
    assert require_persisted_q_triplet(0.1, 0.2, 0.3) == {
        "q_action": 0.1,
        "q_hypothesis": 0.2,
        "q_relevance": 0.3,
    }
    with pytest.raises(SynapseDataContractError, match="q_action must be a finite Q-value"):
        require_finite_q("not-a-q", "q_action")
    with pytest.raises(SynapseDataContractError, match="q_action must be a finite Q-value"):
        require_finite_q(float("nan"), "q_action")
    with pytest.raises(SynapseDataContractError, match="q_hypothesis must be a finite Q-value"):
        require_persisted_q_triplet(0.5, 2.0, 0.5)


@pytest.mark.parametrize("remove_field", ("id", "metadata"))
def test_synapse_query_contract_rejects_missing_public_fields(remove_field: str) -> None:
    row = _valid_row()
    del row[remove_field]

    with pytest.raises(SynapseDataContractError, match="key set"):
        validate_synapse_query_row(row)


def test_synapse_query_contract_rejects_extra_public_fields() -> None:
    row = _valid_row()
    row["unexpected"] = "value"

    with pytest.raises(SynapseDataContractError, match="key set"):
        validate_synapse_query_row(row)


@pytest.mark.asyncio
async def test_sqlite_synapse_query_returns_only_the_public_closed_row_shape(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "synapses.sqlite"), vector_dim=8)
    await store.record_synapse(
        tenant_id="tenant-a",
        agent_id="agent-a",
        action_type="tool_call",
        action_data={"tool": "search"},
        metadata={"source": "test"},
        client_id="client-a",
    )

    row = (await store.query_synapses(tenant_id="tenant-a", min_q=0.0))[0]
    assert set(row) == set(SYNAPSE_QUERY_FIELDS)
    assert row["client_id"] == "client-a"
    assert row["metadata"] == {"source": "test"}
    assert "tenant_id" not in row


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("column", "value", "message"),
    (
        ("id", "not-a-uuid", "UUID"),
        ("agent_id", b"agent-a", "agent_id must be a string"),
        ("created_at", "not-a-timestamp", "created_at must be an offset timestamp"),
        ("q_action", float("inf"), "q_action must be a finite Q-value"),
        ("action_data", "[]", "action_data must be a JSON object"),
        ("metadata", "[]", "metadata must be a JSON object"),
    ),
)
async def test_sqlite_query_rejects_raw_durable_synapse_corruption(
    tmp_path: Path, column: str, value: object, message: str
) -> None:
    db_path = tmp_path / "corrupt-synapses.sqlite"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    recorded = await store.record_synapse(
        tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call"
    )
    del store

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            f"UPDATE synapses SET {column} = ? WHERE id = ?", (value, recorded["id"])
        )
        connection.commit()
        assert connection.execute(f"SELECT {column} FROM synapses").fetchone() == (value,)

    reopened = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    with pytest.raises(SynapseDataContractError, match=message):
        await reopened.query_synapses(tenant_id="tenant-a", min_q=0.0)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute(f"SELECT {column} FROM synapses").fetchone() == (value,)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("projection", "message"),
    (
        ("id, agent_id", "key set"),
        (f"{', '.join(SYNAPSE_QUERY_FIELDS)}, 'extra' AS unexpected", "key set"),
    ),
)
async def test_sqlite_query_rejects_missing_or_extra_raw_persisted_projection(
    tmp_path: Path, projection: str, message: str
) -> None:
    db_path = tmp_path / "projection-synapses.sqlite"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    await store.record_synapse(tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call")

    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(f"SELECT {projection} FROM synapses").fetchone()
        assert row is not None
        with pytest.raises(SynapseDataContractError, match=message):
            validate_synapse_query_row(dict(row))


@pytest.mark.asyncio
@pytest.mark.parametrize("corrupt_metadata", ("[]", "not-json"))
async def test_sqlite_reopen_rejects_raw_corrupt_synapse_metadata(
    tmp_path: Path, corrupt_metadata: str
) -> None:
    db_path = tmp_path / "corrupt-synapses.sqlite"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    recorded = await store.record_synapse(
        tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call"
    )
    del store

    with sqlite3.connect(db_path) as connection:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            "UPDATE synapses SET metadata = ? WHERE id = ?",
            (corrupt_metadata, recorded["id"]),
        )
        connection.commit()

    reopened = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    with pytest.raises(SynapseDataContractError, match="metadata must be a JSON object"):
        await reopened.query_synapses(tenant_id="tenant-a", min_q=0.0)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT metadata FROM synapses").fetchone() == (corrupt_metadata,)


@pytest.mark.asyncio
async def assert_postgres_query_rejects_raw_nonobject_metadata_without_omitting_the_row(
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
            _ = await admin.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            _ = await admin.execute("ALTER TABLE synapses DROP CONSTRAINT synapses_metadata_check")
            _ = await admin.execute(
                "UPDATE synapses SET metadata = '[]'::jsonb WHERE id = %s", (recorded["id"],)
            )
            result = await admin.execute(
                "SELECT metadata::text FROM synapses WHERE id = %s", (recorded["id"],)
            )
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
async def assert_postgres_query_rejects_raw_durable_synapse_corruption(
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
        recorded = await store.record_synapse(
            tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call"
        )
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            _ = await admin.execute(prepare.encode())
            _ = await admin.execute(mutation.encode())
            raw_value_query = sql.SQL("SELECT {}::text FROM synapses WHERE id::text = %s").format(
                sql.Identifier(field)
            )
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
                with pytest.raises(
                    (SynapseDataContractError, errors.UndefinedFunction), match=message
                ):
                    await store.query_synapses(tenant_id="tenant-a", min_q=0.0)

            result = await admin.execute(raw_value_query, (recorded["id"],))
            assert await result.fetchone() == (expected,)
        finally:
            await admin.close()


@pytest.mark.asyncio
async def assert_postgres_rejects_raw_invalid_synapse_uuid_without_rewriting_the_row(
    brain_test_dsn: str,
) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        recorded = await store.record_synapse(
            tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call"
        )
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            _ = await admin.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            with pytest.raises(
                errors.InvalidTextRepresentation, match="invalid input syntax for type uuid"
            ):
                await admin.execute("UPDATE synapses SET id = 'not-a-uuid'")
            result = await admin.execute("SELECT id::text FROM synapses")
            assert await result.fetchone() == (recorded["id"],)
        finally:
            await admin.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", (False, True))
async def assert_postgres_query_contract_rejects_missing_or_extra_projection(
    brain_test_dsn: str, extra: bool
) -> None:
    from uuid import uuid4

    schema = f"synapse_row_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        await store.record_synapse(
            tenant_id="tenant-a", agent_id="agent-a", action_type="tool_call"
        )
        row = dict((await store.query_synapses(tenant_id="tenant-a", min_q=0.0))[0])
        if extra:
            row["unexpected"] = "value"
        else:
            del row["metadata"]
        with pytest.raises(SynapseDataContractError, match="key set"):
            validate_synapse_query_row(row)
