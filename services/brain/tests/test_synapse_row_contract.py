"""Closed durable BrainSynapse query-row parity tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from services.brain.tests._outcome_observation_support import RawSynapseRow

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
