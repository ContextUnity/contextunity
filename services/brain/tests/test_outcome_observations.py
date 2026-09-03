from __future__ import annotations

import json
import sqlite3
from datetime import timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.narrowing import as_float, as_json_dict
from contextunity.core.types import JsonDict
from pydantic import ValidationError
from services.brain.tests._outcome_observation_support import (
    DURABLE_Q_CORRUPTIONS,
    DurableQField,
    OutcomeObservationWire,
    TerminalTraceFixture,
    terminal_trace_fixture,
)

from contextunity.brain.core.exceptions import BrainValidationError, SynapseDataContractError
from contextunity.brain.payloads.outcomes import OutcomeObservationPayload
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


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


def _insert_terminal_trace(db_path: Path, trace: TerminalTraceFixture) -> None:
    with _sqlite_connection(db_path) as db:
        db.execute(
            """INSERT INTO execution_traces
            (id, tenant_id, agent_id, graph_name, graph_run_id, payload_digest,
             terminal_status, terminal_reason, trace_schema_version, final_verdict)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trace["trace_id"],
                trace["tenant_id"],
                trace["agent_id"],
                trace["graph_name"],
                trace["graph_run_id"],
                trace["payload_digest"],
                trace["terminal_status"],
                trace["terminal_reason"],
                trace["trace_schema_version"],
                json.dumps(trace["final_verdict"], separators=(",", ":")),
            ),
        )
        db.commit()


def _sqlite_connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


async def _synapse_rows(store: SqliteBrainStore, tenant_id: str) -> list[JsonDict]:
    return await store.query_synapses(tenant_id=tenant_id, min_q=0.0, limit=10)


def _assert_no_processed_events(rows: list[JsonDict]) -> None:
    for row in rows:
        assert "processed_reward_events" not in as_json_dict(row["metadata"])


def test_outcome_payload_is_closed_and_carries_no_q_or_synapse_authority() -> None:
    parsed = OutcomeObservationPayload.model_validate(_payload())
    assert parsed.source_authority == "operator_review/v1"
    same_instant = OutcomeObservationPayload.model_validate(
        _payload(occurred_at="2026-07-20T02:00:00+02:00")
    )
    assert parsed.occurred_at == same_instant.occurred_at
    assert same_instant.occurred_at.utcoffset() == timedelta(0)
    assert same_instant.occurred_at.tzinfo == timezone.utc

    with pytest.raises(ValidationError):
        OutcomeObservationPayload.model_validate(_payload(q_action=1.0))
    with pytest.raises(ValidationError):
        OutcomeObservationPayload.model_validate(_payload(synapse_id=str(uuid4())))
    with pytest.raises(ValidationError, match="source_authority"):
        OutcomeObservationPayload.model_validate(_payload(source_authority="model_self_report/v1"))


@pytest.mark.asyncio
async def test_sqlite_outcome_resolver_applies_attributed_synapse_once(tmp_path: Path) -> None:
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    tenant = "tenant-a"
    run_id = str(uuid4())
    trace_id = str(uuid4())
    synapse = await store.record_synapse(
        tenant_id=tenant,
        agent_id="agent-a",
        action_type="node_execution",
        graph_name="project:p:g",
        graph_run_id=run_id,
        node_id="worker",
        node_name="worker",
        node_role="worker",
    )
    verdict_digest = "b" * 64
    _insert_terminal_trace(
        db_path,
        terminal_trace_fixture(
            trace_id=trace_id,
            tenant_id=tenant,
            graph_run_id=run_id,
            verdict_digest=verdict_digest,
            attribution_candidates=[str(synapse["id"])],
            fault_class=None,
        ),
    )
    observation = OutcomeObservationPayload.model_validate(
        _payload(trace_id=trace_id, graph_run_id=run_id, verdict_digest=verdict_digest)
    )

    first = await store.resolve_outcome_observation(
        tenant_id=tenant,
        observation=observation,
        policy_version="contextunity.outcome-resolution/v1",
    )
    replay = await store.resolve_outcome_observation(
        tenant_id=tenant,
        observation=OutcomeObservationPayload.model_validate(
            _payload(
                trace_id=trace_id,
                graph_run_id=run_id,
                verdict_digest=verdict_digest,
                occurred_at="2026-07-20T02:00:00+02:00",
            )
        ),
        policy_version="contextunity.outcome-resolution/v1",
    )

    rows = await _synapse_rows(store, tenant)
    assert first["decision"] == "applied"
    assert first["applied_synapse_ids"] == [synapse["id"]]
    assert replay["decision"] == "duplicate"
    assert as_float(rows[0]["q_action"]) > 0.5
    _assert_no_processed_events(rows)
    with _sqlite_connection(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcome_synapse_effects").fetchone() == (1,)

    conflicting = observation.model_copy(update={"observation_kind": "verified_failure"})
    with pytest.raises(BrainValidationError, match="conflicting outcome observation"):
        await store.resolve_outcome_observation(
            tenant_id=tenant,
            observation=conflicting,
            policy_version="contextunity.outcome-resolution/v1",
        )


@pytest.mark.asyncio
async def test_sqlite_outcome_resolver_ineligible_mutation_classes_preserve_full_rows(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    tenant = "tenant-a"
    infra_run, neutral_run = str(uuid4()), str(uuid4())
    infra = await store.record_synapse(
        tenant_id=tenant,
        agent_id="agent-infra",
        action_type="node_execution",
        graph_run_id=infra_run,
    )
    neutral = await store.record_synapse(
        tenant_id=tenant,
        agent_id="agent-neutral",
        action_type="node_execution",
        graph_run_id=neutral_run,
    )
    infra_digest, neutral_digest = "d" * 64, "e" * 64
    neutral_trace = str(uuid4())
    _insert_terminal_trace(
        db_path,
        terminal_trace_fixture(
            trace_id=neutral_trace,
            tenant_id=tenant,
            graph_run_id=neutral_run,
            verdict_digest=neutral_digest,
            attribution_candidates=[str(neutral["id"])],
            fault_class="agent_fault",
        ),
    )
    before = await _synapse_rows(store, tenant)

    infra_trace = terminal_trace_fixture(
        trace_id=str(uuid4()),
        tenant_id=tenant,
        graph_run_id=infra_run,
        verdict_digest=infra_digest,
        attribution_candidates=[str(infra["id"])],
        fault_class="infra_fault",
        terminal_status="failed",
        terminal_reason="failed",
    )
    _insert_terminal_trace(db_path, infra_trace)
    infra_receipt = await store.resolve_outcome_observation(
        tenant_id=tenant,
        observation=OutcomeObservationPayload.model_validate(
            _payload(
                trace_id=infra_trace["trace_id"],
                graph_run_id=infra_run,
                verdict_digest=infra_digest,
                observation_kind="verified_failure",
                source_ref="review:infra",
                idempotency_key="outcome-infra",
            )
        ),
        policy_version="contextunity.outcome-resolution/v1",
    )
    neutral_receipt = await store.resolve_outcome_observation(
        tenant_id=tenant,
        observation=OutcomeObservationPayload.model_validate(
            _payload(
                trace_id=neutral_trace,
                graph_run_id=neutral_run,
                verdict_digest=neutral_digest,
                observation_kind="neutral",
                source_ref="review:neutral",
                idempotency_key="outcome-neutral",
            )
        ),
        policy_version="contextunity.outcome-resolution/v1",
    )

    after = await _synapse_rows(store, tenant)
    assert infra_receipt["decision"] == "no_change"
    assert neutral_receipt["decision"] == "no_change"
    assert after == before
    _assert_no_processed_events(after)
    with _sqlite_connection(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM outcome_synapse_effects").fetchone() == (0,)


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
async def test_sqlite_outcome_resolver_rejects_malformed_durable_q_without_effect(
    tmp_path: Path,
    tenant: str,
    observation_kind: str,
    fault_class: str | None,
    terminal_status: str,
    terminal_reason: str,
    q_field: DurableQField,
    corruption_kind: str,
    malformed_value: object,
) -> None:
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    run_id, trace_id = str(uuid4()), str(uuid4())
    valid = await store.record_synapse(
        tenant_id=tenant, agent_id="agent-a", action_type="node_execution", graph_run_id=run_id
    )
    malformed = await store.record_synapse(
        tenant_id=tenant, agent_id="agent-b", action_type="node_execution", graph_run_id=run_id
    )
    digest = "f" * 64
    _insert_terminal_trace(
        db_path,
        terminal_trace_fixture(
            trace_id=trace_id,
            tenant_id=tenant,
            graph_run_id=run_id,
            verdict_digest=digest,
            attribution_candidates=[str(valid["id"]), str(malformed["id"])],
            fault_class=fault_class,
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
        ),
    )
    with _sqlite_connection(db_path) as db:
        db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute(
            f"UPDATE synapses SET {q_field} = ? WHERE id = ?", (malformed_value, malformed["id"])
        )
        db.commit()
        before_valid = db.execute("SELECT * FROM synapses WHERE id = ?", (valid["id"],)).fetchone()
        before_malformed = db.execute(
            "SELECT * FROM synapses WHERE id = ?", (malformed["id"],)
        ).fetchone()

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

    with _sqlite_connection(db_path) as db:
        after_valid = db.execute("SELECT * FROM synapses WHERE id = ?", (valid["id"],)).fetchone()
        after_malformed = db.execute(
            "SELECT * FROM synapses WHERE id = ?", (malformed["id"],)
        ).fetchone()
        assert after_valid == before_valid
        assert after_malformed == before_malformed
        assert db.execute("SELECT COUNT(*) FROM outcome_observations").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM outcome_synapse_effects").fetchone() == (0,)


@pytest.mark.asyncio
async def test_outcome_effect_requires_same_tenant_observation_and_synapse(tmp_path: Path) -> None:
    db_path = tmp_path / "brain-effect-integrity.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    tenant_a, tenant_b = "tenant-a", "tenant-b"
    synapse_a = await store.record_synapse(
        tenant_id=tenant_a, agent_id="agent-a", action_type="node_execution"
    )
    synapse_b = await store.record_synapse(
        tenant_id=tenant_b, agent_id="agent-b", action_type="node_execution"
    )
    with _sqlite_connection(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO outcome_synapse_effects (effect_id, tenant_id, observation_id, synapse_id, source_authority, idempotency_key, policy_version) VALUES (?, ?, ?, ?, 'operator_review/v1', 'orphan', 'contextunity.outcome-resolution/v1')""",
                (str(uuid4()), tenant_a, str(uuid4()), str(synapse_a["id"])),
            )
            db.commit()
        db.rollback()

    foreign_trace_id = str(uuid4())
    with _sqlite_connection(db_path) as db:
        db.execute(
            """INSERT INTO execution_traces (id, tenant_id, agent_id, graph_name, graph_run_id, payload_digest, terminal_status, terminal_reason, trace_schema_version, final_verdict) VALUES (?, ?, 'agent-b', 'project:p:g', ?, ?, 'succeeded', 'verified_success', 'contextunity.execution-trace/v6', '{}')""",
            (foreign_trace_id, tenant_b, str(uuid4()), "d" * 64),
        )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO outcome_observations (observation_id, tenant_id, trace_id, graph_run_id, verdict_digest, observation_kind, source_authority, source_ref, occurred_at, idempotency_key, canonical_digest, policy_version, resolution_receipt) VALUES (?, ?, ?, ?, ?, 'neutral', 'operator_review/v1', 'review:cross-trace', '2026-07-20T00:00:00+00:00', 'cross-trace', ?, 'contextunity.outcome-resolution/v1', '{}')""",
                (str(uuid4()), tenant_a, foreign_trace_id, str(uuid4()), "e" * 64, "f" * 64),
            )

    trace_id, observation_id = str(uuid4()), str(uuid4())
    with _sqlite_connection(db_path) as db:
        db.execute(
            """INSERT INTO execution_traces (id, tenant_id, agent_id, graph_name, graph_run_id, payload_digest, terminal_status, terminal_reason, trace_schema_version, final_verdict) VALUES (?, ?, 'agent-a', 'project:p:g', ?, ?, 'succeeded', 'verified_success', 'contextunity.execution-trace/v6', '{}')""",
            (trace_id, tenant_a, str(uuid4()), "a" * 64),
        )
        db.execute(
            """INSERT INTO outcome_observations (observation_id, tenant_id, trace_id, graph_run_id, verdict_digest, observation_kind, source_authority, source_ref, occurred_at, idempotency_key, canonical_digest, policy_version, resolution_receipt) VALUES (?, ?, ?, ?, ?, 'neutral', 'operator_review/v1', 'review:scope', '2026-07-20T00:00:00+00:00', 'scope', ?, 'contextunity.outcome-resolution/v1', '{}')""",
            (observation_id, tenant_a, trace_id, str(uuid4()), "b" * 64, "c" * 64),
        )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO outcome_synapse_effects (effect_id, tenant_id, observation_id, synapse_id, source_authority, idempotency_key, policy_version) VALUES (?, ?, ?, ?, 'operator_review/v1', 'cross-tenant', 'contextunity.outcome-resolution/v1')""",
                (str(uuid4()), tenant_a, observation_id, str(synapse_b["id"])),
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """INSERT INTO outcome_synapse_effects (effect_id, tenant_id, observation_id, synapse_id, source_authority, idempotency_key, policy_version) VALUES (?, ?, ?, ?, 'unsupported/v1', 'unsupported-authority', 'contextunity.outcome-resolution/v1')""",
                (str(uuid4()), tenant_a, observation_id, str(synapse_a["id"])),
            )


@pytest.mark.asyncio
async def test_outcome_resolver_never_learns_from_test_tenant(tmp_path: Path) -> None:
    db_path = tmp_path / "brain-test.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    tenant, run_id, trace_id, digest = "_test", str(uuid4()), str(uuid4()), "f" * 64
    synapse = await store.record_synapse(
        tenant_id=tenant, agent_id="agent-test", action_type="node_execution", graph_run_id=run_id
    )
    _insert_terminal_trace(
        db_path,
        terminal_trace_fixture(
            trace_id=trace_id,
            tenant_id=tenant,
            graph_run_id=run_id,
            verdict_digest=digest,
            attribution_candidates=[str(synapse["id"])],
            fault_class=None,
        ),
    )
    receipt = await store.resolve_outcome_observation(
        tenant_id=tenant,
        observation=OutcomeObservationPayload.model_validate(
            _payload(
                trace_id=trace_id,
                graph_run_id=run_id,
                verdict_digest=digest,
                source_ref="review:test-tenant",
                idempotency_key="outcome-test-tenant",
            )
        ),
        policy_version="contextunity.outcome-resolution/v1",
    )
    rows = await _synapse_rows(store, tenant)
    assert receipt["decision"] == "no_change"
    assert as_float(rows[0]["q_action"]) == 0.5
