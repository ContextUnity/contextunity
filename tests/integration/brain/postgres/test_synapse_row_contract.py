"""Live PostgreSQL synapse query-row contract scenarios."""

from __future__ import annotations

import pytest

from services.brain.tests.test_synapse_row_contract import (
    assert_postgres_query_contract_rejects_missing_or_extra_projection,
    assert_postgres_query_rejects_raw_durable_synapse_corruption,
    assert_postgres_query_rejects_raw_nonobject_metadata_without_omitting_the_row,
    assert_postgres_rejects_raw_invalid_synapse_uuid_without_rewriting_the_row,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_query_rejects_raw_nonobject_metadata_without_omitting_the_row(brain_test_dsn: str) -> None:
    await assert_postgres_query_rejects_raw_nonobject_metadata_without_omitting_the_row(brain_test_dsn)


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
            "ALTER TABLE synapses ALTER COLUMN created_at DROP DEFAULT; ALTER TABLE synapses ALTER COLUMN created_at TYPE text USING 'not-a-timestamp'",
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
    brain_test_dsn: str, prepare: str, mutation: str, field: str, expected: str, message: str
) -> None:
    await assert_postgres_query_rejects_raw_durable_synapse_corruption(
        brain_test_dsn, prepare, mutation, field, expected, message
    )


@pytest.mark.asyncio
async def test_postgres_rejects_raw_invalid_synapse_uuid_without_rewriting_the_row(brain_test_dsn: str) -> None:
    await assert_postgres_rejects_raw_invalid_synapse_uuid_without_rewriting_the_row(brain_test_dsn)


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", (False, True))
async def test_postgres_query_contract_rejects_missing_or_extra_projection(brain_test_dsn: str, extra: bool) -> None:
    await assert_postgres_query_contract_rejects_missing_or_extra_projection(brain_test_dsn, extra)
