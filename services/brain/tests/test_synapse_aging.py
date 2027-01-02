"""Synapse Q-value aging through BrainService over real SQLite storage.

The PostgreSQL adapter runs here against a scripted connection: these tests pin the
statements and decisions it issues, not PostgreSQL's execution of them.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import create_autospec
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.faults import (
    AGENT_FAULT,
    INFRA_FAULT,
    POLICY_FAULT,
    REFERENCE_FAULT,
    UPSTREAM_FAULT,
)
from contextunity.core.narrowing import as_str
from contextunity.core.permissions import Permissions
from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_object_list
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from contextunity.brain.core.config.main import (
    BrainConfig,
    SynapsesConfig,
    load_config,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.exceptions import BrainValidationError, SynapseDataContractError
from contextunity.brain.payloads import UpdateSynapseQPayload
from contextunity.brain.reward_constants import q_composite
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.handlers import synapses as synapse_handlers
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store import synapses as postgres_synapses
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.synapse_row_contract import (
    SynapseQIdempotencyLedger,
    SynapseQUpdateCommand,
    SynapseQUpdateDisposition,
    SynapseQUpdateFence,
    SynapseQUpdatePlan,
    SynapseQUpdateReceipt,
    SynapseQWriteIntent,
    synapse_q_update_receipts,
)
from contextunity.brain.synapse_aging import (
    SynapseAgingOutcome,
    SynapseAgingPolicy,
    SynapseQTriplet,
    compute_aging_window_key,
    evaluate_aging_candidate,
)

TENANT = "tenant-a"
WINDOW = 3_600
STALE = 7_200
# A window boundary far enough ahead that freshly recorded rows are stale.
LATER = datetime.fromtimestamp((int(datetime.now(UTC).timestamp()) // WINDOW + 48) * WINDOW, tz=UTC)
AGING = SynapsesConfig(
    enabled=True,
    aging_enabled=True,
    aging_stale_after_seconds=STALE,
    aging_decay_factor=0.5,
    aging_neutral_q=0.5,
    aging_idempotency_window_seconds=WINDOW,
    aging_max_candidates_per_cycle=3,
)
type Configure = Callable[[SynapsesConfig], None]


@pytest.fixture
def configure() -> Iterator[Configure]:
    def apply(synapses: SynapsesConfig) -> None:
        set_core_config(BrainConfig(synapses=synapses))

    apply(AGING)
    yield apply
    reset_core_config()


async def _record(
    sqlite_store: SqliteBrainStore,
    tenant_id: str = TENANT,
    q: float = 0.9,
    fault_class: str | None = None,
    status: str = "active",
) -> str:
    row = await sqlite_store.record_synapse(
        tenant_id=tenant_id,
        agent_id="agent",
        action_type="tool_call",
        q_action=q,
        q_hypothesis=q,
        q_relevance=q,
        fault_class=fault_class,
        status=status,
    )
    return as_str(row["id"])


async def _rows(sqlite_store: SqliteBrainStore, tenant_id: str = TENANT) -> list[JsonDict]:
    return await sqlite_store.query_synapses(tenant_id=tenant_id, min_q=0.0, limit=100)


@pytest.mark.parametrize(
    "synapses",
    [
        SynapsesConfig(enabled=True),
        AGING.model_copy(update={"aging_enabled": False}),
        AGING.model_copy(update={"enabled": False}),
    ],
    ids=["shipped-default", "aging-off", "synapses-off"],
)
@pytest.mark.asyncio
async def test_gate_off_dispatches_nothing(
    sqlite_store: SqliteBrainStore,
    configure: Configure,
    monkeypatch: pytest.MonkeyPatch,
    synapses: SynapsesConfig,
) -> None:
    _ = await _record(sqlite_store)
    before = await _rows(sqlite_store)
    configure(synapses)

    async def unexpected(**_: object) -> list[JsonDict]:
        raise AssertionError("gate-off cycle reached storage")

    with monkeypatch.context() as patch:
        patch.setattr(sqlite_store, "query_synapses", unexpected)
        result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
            tenant_id=TENANT, now=LATER
        )

    assert (result.enabled, result.window_key, result.decisions) == (False, None, ())
    assert await _rows(sqlite_store) == before


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    "tenant_id",
    ["project:*", "*", "tenant-*", "project", "project:x", "system", "system:job"]
    + ["", " ", " tenant-a "],
)
@pytest.mark.asyncio
async def test_cycle_rejects_a_non_concrete_tenant_before_storage(
    monkeypatch: pytest.MonkeyPatch, sqlite_store: SqliteBrainStore, tenant_id: str
) -> None:
    _ = await _record(sqlite_store, tenant_id)
    row = (await _rows(sqlite_store, tenant_id))[0]
    statements: list[str] = []
    _trace_sqlite(monkeypatch, statements.append)

    with pytest.raises(BrainValidationError, match="requires a concrete tenant_id"):
        _ = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
            tenant_id=tenant_id, now=LATER
        )

    assert statements == []
    decision = evaluate_aging_candidate(
        row, tenant_id=tenant_id, policy=SynapseAgingPolicy.from_config(AGING), now=LATER
    )
    assert decision.outcome is SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_cycle_decays_once_per_window_and_storage_derives_composite(
    sqlite_store: SqliteBrainStore,
) -> None:
    recorded = await sqlite_store.record_synapse(
        tenant_id=TENANT,
        agent_id="agent",
        action_type="tool_call",
        q_action=1.0,
        q_hypothesis=0.0,
        q_relevance=0.9,
    )
    service = BrainService(storage=sqlite_store)

    first = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)
    aged = await _rows(sqlite_store)
    last_instant = LATER + timedelta(seconds=WINDOW - 1)
    replay = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=last_instant)
    replayed = await _rows(sqlite_store)
    following = await service.run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER + timedelta(seconds=WINDOW)
    )

    applied = first.decisions[0]
    assert applied.outcome is SynapseAgingOutcome.APPLIED
    assert applied.synapse_id == recorded["id"]
    assert applied.q_before == SynapseQTriplet(q_action=1.0, q_hypothesis=0.0, q_relevance=0.9)
    assert applied.q_after == SynapseQTriplet(q_action=0.75, q_hypothesis=0.25, q_relevance=0.7)
    assert applied.q_composite_before == recorded["q_composite"]
    assert applied.q_composite_after == q_composite(0.75, 0.25, 0.7) == aged[0]["q_composite"]
    assert (aged[0]["q_action"], aged[0]["q_hypothesis"], aged[0]["q_relevance"]) == (
        0.75,
        0.25,
        0.7,
    )
    assert aged[0]["metadata"] == {"processed_aging_windows": [first.window_key]}

    assert replay.window_key == first.window_key
    assert replay.decisions[0].outcome is SynapseAgingOutcome.SKIPPED_ALREADY_AGED
    assert replay.decisions[0].reason == "window already applied"
    assert replayed == aged

    assert following.window_key != first.window_key
    assert following.decisions[0].q_after == SynapseQTriplet(
        q_action=0.625, q_hypothesis=0.375, q_relevance=0.6
    )
    final = (await _rows(sqlite_store))[0]
    assert final["q_relevance"] == 0.6
    assert final["q_composite"] == q_composite(0.625, 0.375, 0.6)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    ("tenant_id", "q", "fault_class", "status", "outcome"),
    [
        ("_test", 0.9, None, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT),
        ("_doc", 0.9, None, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT),
        ("_system", 0.9, None, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT),
        ("_audit", 0.9, None, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT),
        ("_custom", 0.9, None, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_TENANT),
        (TENANT, 0.9, INFRA_FAULT, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_FAULT),
        (TENANT, 0.9, UPSTREAM_FAULT, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_FAULT),
        (TENANT, 0.9, POLICY_FAULT, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_FAULT),
        (TENANT, 0.9, REFERENCE_FAULT, "active", SynapseAgingOutcome.SKIPPED_EXCLUDED_FAULT),
        (TENANT, 0.5, None, "active", SynapseAgingOutcome.SKIPPED_UNCHANGED),
        (TENANT, 0.0, AGENT_FAULT, "active", SynapseAgingOutcome.APPLIED),
        (TENANT, 1.0, None, "confirmed", SynapseAgingOutcome.APPLIED),
    ],
)
@pytest.mark.asyncio
async def test_cycle_mutates_only_eligible_synapses(
    sqlite_store: SqliteBrainStore,
    tenant_id: str,
    q: float,
    fault_class: str | None,
    status: str,
    outcome: SynapseAgingOutcome,
) -> None:
    _ = await _record(sqlite_store, tenant_id, q, fault_class, status)
    before = await _rows(sqlite_store, tenant_id)

    result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=tenant_id, now=LATER
    )

    assert [decision.outcome for decision in result.decisions] == [outcome]
    after = await _rows(sqlite_store, tenant_id)
    assert (after != before) is (outcome is SynapseAgingOutcome.APPLIED)


@pytest.mark.parametrize(
    ("age_seconds", "status", "outcome"),
    [
        (STALE, "active", SynapseAgingOutcome.ELIGIBLE),
        (STALE - 1, "active", SynapseAgingOutcome.SKIPPED_NOT_STALE),
        (-1, "active", SynapseAgingOutcome.SKIPPED_NOT_STALE),
        *(
            (STALE, status, SynapseAgingOutcome.SKIPPED_INACTIVE_STATUS)
            for status in (
                "archived",
                "superseded",
                "outdated",
                "contradicted",
                "merged",
                "deleted",
            )
        ),
    ],
)
@pytest.mark.asyncio
async def test_staleness_boundary_and_lifecycle_eligibility(
    sqlite_store: SqliteBrainStore, age_seconds: int, status: str, outcome: SynapseAgingOutcome
) -> None:
    _ = await _record(sqlite_store)
    row = (await _rows(sqlite_store))[0]
    now = datetime.fromisoformat(as_str(row["updated_at"])) + timedelta(seconds=age_seconds)

    decision = evaluate_aging_candidate(
        {**row, "status": status},
        tenant_id=TENANT,
        policy=SynapseAgingPolicy.from_config(AGING),
        now=now,
    )

    assert decision.outcome is outcome
    assert (decision.q_after is not None) is (outcome is SynapseAgingOutcome.ELIGIBLE)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(("limit", "expected"), [(None, 3), (2, 2), (50, 3)])
@pytest.mark.asyncio
async def test_cycle_bounds_candidates_in_rank_order(
    sqlite_store: SqliteBrainStore, limit: int | None, expected: int
) -> None:
    ids = [await _record(sqlite_store, q=q) for q in (0.6, 0.7, 0.8, 0.9)]

    result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER, limit=limit
    )

    assert [decision.synapse_id for decision in result.decisions] == ids[::-1][:expected]


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_inactive_rows_take_no_cap_slot_and_no_decision(
    sqlite_store: SqliteBrainStore,
) -> None:
    for status in ("outdated", "archived", "contradicted", "superseded", "merged", "deleted"):
        _ = await _record(sqlite_store, q=1.0, status=status)
    live = await _record(sqlite_store, q=0.6)

    result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER, limit=1
    )

    assert [(item.synapse_id, item.outcome.value) for item in result.decisions] == [
        (live, "applied")
    ]
    for status in ("outdated", "archived", "contradicted", "superseded", "merged", "deleted"):
        (row,) = await sqlite_store.query_synapses(tenant_id=TENANT, status=status, min_q=0.0)
        assert (row["q_action"], row["metadata"]) == (1.0, {})


def _trace_sqlite(patch: pytest.MonkeyPatch, observe: Callable[[str], None]) -> None:
    """Report every statement that later SQLite connections start."""
    connect = sqlite3.connect

    def traced(
        path: str, *, check_same_thread: bool, factory: type[sqlite3.Connection], timeout: float
    ) -> sqlite3.Connection:
        db = connect(path, check_same_thread=check_same_thread, factory=factory, timeout=timeout)
        db.set_trace_callback(observe)
        return db

    patch.setattr(sqlite3, "connect", traced)


def _interleave(
    sqlite_store: SqliteBrainStore, patch: pytest.MonkeyPatch, peer: Callable[[], Awaitable[object]]
) -> None:
    """Run ``peer`` after a cycle reads its candidates and before it writes."""
    read = sqlite_store.query_synapses

    async def query(*, tenant_id: str, min_q: float, limit: int) -> list[JsonDict]:
        rows = await read(tenant_id=tenant_id, min_q=min_q, limit=limit)
        _ = await peer()
        return rows

    patch.setattr(sqlite_store, "query_synapses", query)


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_identical_concurrent_cycles_report_one_decay(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = {await _record(sqlite_store, q=q) for q in (0.9, 0.7)}
    service = BrainService(storage=sqlite_store)
    with monkeypatch.context() as patch:
        _interleave(sqlite_store, patch, asyncio.Barrier(2).wait)
        results = await asyncio.gather(
            *(service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER) for _ in range(2))
        )

    outcomes = [{item.outcome.value for item in result.decisions} for result in results]
    assert sorted(map(sorted, outcomes)) == [["applied"], ["skipped_already_aged"]]
    rows = await _rows(sqlite_store)
    assert {as_str(row["id"]) for row in rows} == ids
    assert [row["q_action"] for row in rows] == [0.7, 0.6]
    assert all(
        row["metadata"] == {"processed_aging_windows": [results[0].window_key]} for row in rows
    )


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    ("fault_class", "status", "q"),
    [(INFRA_FAULT, None, 0.2), (None, "archived", None), (None, None, 0.2)],
    ids=["fault", "status", "reward"],
)
@pytest.mark.asyncio
async def test_peer_change_after_read_is_preserved(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
    fault_class: str | None,
    status: str | None,
    q: float | None,
) -> None:
    raced = await _record(sqlite_store, q=0.9)
    untouched = await _record(sqlite_store, q=0.7)

    async def peer() -> JsonDict | None:
        return await sqlite_store.update_synapse_q(
            tenant_id=TENANT,
            synapse_id=raced,
            q_action=q,
            fault_class=fault_class,
            status=status,
            idempotency_key="peer",
        )

    with monkeypatch.context() as patch:
        _interleave(sqlite_store, patch, peer)
        result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
            tenant_id=TENANT, now=LATER
        )

    assert {item.synapse_id: item.outcome.value for item in result.decisions} == {
        raced: "skipped_conflict",
        untouched: "applied",
    }
    assert result.decisions[0].q_after is None
    row = next(
        row
        for row in await sqlite_store.query_synapses(
            tenant_id=TENANT, min_q=0.0, status=status or "active", limit=9
        )
        if row["id"] == raced
    )
    assert (row["q_action"], row["q_hypothesis"], row["fault_class"]) == (
        q or 0.9,
        0.9,
        fault_class,
    )
    assert row["metadata"] == {"processed_reward_events": ["peer"]}


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_sqlite_cycle_waits_for_an_uncommitted_peer_and_rechecks(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    synapse_id = await _record(sqlite_store)
    writing = threading.Event()

    def observe(statement: str) -> None:
        if "BEGIN IMMEDIATE" in statement or "UPDATE synapses" in statement:
            writing.set()

    with sqlite_store.get_sqlite_connection() as peer, monkeypatch.context() as patch:
        _ = peer.execute("BEGIN IMMEDIATE")
        _ = peer.execute(
            "UPDATE synapses SET fault_class = 'infra_fault', q_action = 0.2 WHERE id = ?",
            (synapse_id,),
        )
        _trace_sqlite(patch, observe)
        cycle = asyncio.create_task(
            BrainService(storage=sqlite_store).run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)
        )
        assert await asyncio.to_thread(writing.wait, 20)
    result = await cycle

    assert [item.outcome.value for item in result.decisions] == ["skipped_conflict"]
    row = (await _rows(sqlite_store))[0]
    assert (row["q_action"], row["fault_class"]) == (0.2, INFRA_FAULT)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    ("change", "outcome"),
    [
        ("DELETE FROM synapses WHERE id = ?", "skipped_missing"),
        # The fence no longer matches either: an unreadable ledger is reported first.
        (
            "UPDATE synapses SET q_action = 0.2, "
            """metadata = '{"processed_aging_windows": "opaque"}' WHERE id = ?""",
            "skipped_unreadable",
        ),
    ],
    ids=["deleted", "damaged-ledger"],
)
@pytest.mark.asyncio
async def test_candidate_lost_after_the_read_is_left_alone_and_survivors_age(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch, change: str, outcome: str
) -> None:
    lost = await _record(sqlite_store, q=0.9)
    survivor = await _record(sqlite_store, q=0.75)
    left: list[list[tuple[object, ...]]] = []

    async def peer() -> None:
        _ = _sql(sqlite_store, change, lost)
        left.append(_sql(sqlite_store, "SELECT * FROM synapses WHERE id = ?", lost))

    with monkeypatch.context() as patch:
        _interleave(sqlite_store, patch, peer)
        result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
            tenant_id=TENANT, now=LATER
        )

    assert {item.synapse_id: item.outcome.value for item in result.decisions} == {
        lost: outcome,
        survivor: "applied",
    }
    assert left == [_sql(sqlite_store, "SELECT * FROM synapses WHERE id = ?", lost)]


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_statement_count_does_not_grow_with_candidates(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    statements: list[str] = []

    counts: list[int] = []
    for tenant_id, size in (("one", 1), ("three", 3), ("none", 0)):
        for _ in range(size):
            _ = await _record(sqlite_store, tenant_id)
        statements.clear()
        with monkeypatch.context() as patch:
            _trace_sqlite(patch, statements.append)
            result = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
                tenant_id=tenant_id, now=LATER
            )
        assert [item.outcome.value for item in result.decisions] == ["applied"] * size
        counts.append(
            sum("FROM synapses" in text or "UPDATE synapses" in text for text in statements)
        )

    assert counts == [3, 3, 1]


@pytest.mark.asyncio
async def test_batch_update_decides_each_command_under_the_lock(
    sqlite_store: SqliteBrainStore,
) -> None:
    synapse_id, other = await _record(sqlite_store), await _record(sqlite_store, q=0.4)
    row = next(row for row in await _rows(sqlite_store) if row["id"] == synapse_id)
    fence = SynapseQUpdateFence.from_row(row)
    before = await _rows(sqlite_store)

    for name, value in (
        ("expected_updated_at", fence.expected_updated_at + timedelta(microseconds=1)),
        ("expected_q_action", 0.8),
        ("expected_q_hypothesis", 0.8),
        ("expected_q_relevance", 0.8),
        ("expected_status", "confirmed"),
        ("expected_fault_class", AGENT_FAULT),
    ):
        command = SynapseQUpdateCommand(
            synapse_id=synapse_id, q_action=0.1, fence=fence.model_copy(update={name: value})
        )
        receipt = (await sqlite_store.apply_synapse_q_updates(tenant_id=TENANT, updates=[command]))[
            0
        ]
        assert receipt.disposition is SynapseQUpdateDisposition.CONFLICT, name
    with pytest.raises(BrainValidationError, match="must not repeat"):
        _ = await sqlite_store.apply_synapse_q_updates(
            tenant_id=TENANT,
            updates=[
                SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.1),
                SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.2),
            ],
        )
    foreign = SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.1)
    denied = await sqlite_store.apply_synapse_q_updates(tenant_id="tenant-b", updates=[foreign])
    assert denied[0].disposition is SynapseQUpdateDisposition.MISSING
    assert await sqlite_store.apply_synapse_q_updates(tenant_id=TENANT, updates=[]) == []
    assert await _rows(sqlite_store) == before

    offset = fence.expected_updated_at.astimezone(timezone(timedelta(hours=5)))
    commands = [
        SynapseQUpdateCommand(synapse_id=str(uuid4()), q_action=0.1),
        SynapseQUpdateCommand(synapse_id=other, q_relevance=7.0, status="confirmed"),
        SynapseQUpdateCommand(
            synapse_id=synapse_id,
            q_action=0.1,
            fault_class=AGENT_FAULT,
            metadata_patch={"note": "kept", "processed_reward_events": []},
            idempotency_key="event",
            fence=fence.model_copy(update={"expected_updated_at": offset}),
        ),
    ]
    first = await sqlite_store.apply_synapse_q_updates(tenant_id=TENANT, updates=commands)
    replay = await sqlite_store.apply_synapse_q_updates(tenant_id=TENANT, updates=commands[2:])

    assert [receipt.disposition.value for receipt in first] == ["missing", "applied", "applied"]
    assert [receipt.synapse_id for receipt in first] == [item.synapse_id for item in commands]
    assert (replay[0].disposition.value, replay[0].row) == ("replayed", first[2].row)
    stored = {row["id"]: row for row in await _rows(sqlite_store)}
    assert (stored[other]["q_relevance"], stored[other]["status"]) == (1.0, "confirmed")
    assert (stored[synapse_id]["q_action"], stored[synapse_id]["fault_class"]) == (0.1, AGENT_FAULT)
    assert stored[synapse_id]["q_composite"] == q_composite(0.1, 0.9, 0.9)
    assert stored[synapse_id]["metadata"] == {"note": "kept", "processed_reward_events": ["event"]}

    erased = await sqlite_store.update_synapse_q(
        tenant_id=TENANT,
        synapse_id=synapse_id,
        metadata_patch={"processed_reward_events": []},
        idempotency_key="later",
    )
    assert erased is not None
    metadata = next(row for row in await _rows(sqlite_store) if row["id"] == synapse_id)["metadata"]
    assert metadata == {"note": "kept", "processed_reward_events": ["event", "later"]}


def test_applied_update_without_a_returned_row_is_rejected() -> None:
    intent = SynapseQWriteIntent(synapse_id=str(uuid4()), q_action=0.1)
    plan = SynapseQUpdatePlan(intent.synapse_id, SynapseQUpdateDisposition.APPLIED, {}, intent)

    with pytest.raises(SynapseDataContractError, match="returned no row"):
        _ = synapse_q_update_receipts([plan], [])


@pytest.mark.asyncio
async def test_batch_rolls_back_when_storage_drops_one_of_its_writes(
    sqlite_store: SqliteBrainStore,
) -> None:
    healthy = await _record(sqlite_store)
    suppressed = await _record(sqlite_store, q=0.7)
    _ = _sql(
        sqlite_store,
        f"""
        CREATE TRIGGER suppress BEFORE UPDATE ON synapses WHEN OLD.id = '{suppressed}'
        BEGIN SELECT RAISE(IGNORE); END
        """,
    )
    before = _sql(sqlite_store, "SELECT * FROM synapses ORDER BY id")

    with pytest.raises(SynapseDataContractError, match="returned no row"):
        _ = await sqlite_store.apply_synapse_q_updates(
            tenant_id=TENANT,
            updates=[
                SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.1)
                for synapse_id in (healthy, suppressed)
            ],
        )

    assert _sql(sqlite_store, "SELECT * FROM synapses ORDER BY id") == before


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    "value", ['{"a":' * 220 + "1" + "}" * 220, "1e400"], ids=["220-levels", "1e400"]
)
@pytest.mark.asyncio
async def test_undecodable_metadata_fails_the_cycle_and_the_batch_closed(
    sqlite_store: SqliteBrainStore, value: str
) -> None:
    healthy = await _record(sqlite_store, q=0.95)
    damaged = await _record(sqlite_store)
    metadata = f'{{"processed_aging_windows": {value}}}'
    assert _sql(sqlite_store, "SELECT json_valid(?)", metadata) == [(1,)]
    _ = _sql(sqlite_store, "UPDATE synapses SET metadata = ? WHERE id = ?", metadata, damaged)
    before = _sql(sqlite_store, "SELECT * FROM synapses ORDER BY id")

    with pytest.raises(SynapseDataContractError, match="metadata must be a JSON object"):
        _ = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
            tenant_id=TENANT, now=LATER
        )
    with pytest.raises(SynapseDataContractError, match="metadata must be a JSON object"):
        _ = await sqlite_store.apply_synapse_q_updates(
            tenant_id=TENANT,
            updates=[
                SynapseQUpdateCommand(
                    synapse_id=synapse_id,
                    q_action=0.1,
                    idempotency_key="window",
                    idempotency_ledger=SynapseQIdempotencyLedger.AGING,
                )
                for synapse_id in (healthy, damaged)
            ],
        )

    assert _sql(sqlite_store, "SELECT * FROM synapses ORDER BY id") == before


MALFORMED_LEDGERS: list[JsonValue] = ["event", 1, [1], [True], ["event", 1], {}, None]


def _damage(
    store: SqliteBrainStore, synapse_id: str, damaged: SynapseQIdempotencyLedger, ledger: JsonValue
) -> None:
    metadata = json.dumps({"kept": 1, damaged.value: ledger})
    _ = _sql(store, "UPDATE synapses SET metadata = ? WHERE id = ?", metadata, synapse_id)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("ledger", MALFORMED_LEDGERS)
@pytest.mark.asyncio
async def test_unreadable_aging_ledger_skips_its_row_and_healthy_peers_age(
    sqlite_store: SqliteBrainStore, ledger: JsonValue
) -> None:
    aging = SynapseQIdempotencyLedger.AGING
    higher = await _record(sqlite_store, q=0.95)
    synapse_id = await _record(sqlite_store)
    lower = await _record(sqlite_store, q=0.7)
    _damage(sqlite_store, synapse_id, aging, ledger)
    before = _sql(sqlite_store, "SELECT * FROM synapses WHERE id = ?", synapse_id)

    service = BrainService(storage=sqlite_store)
    fresh = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=datetime.now(UTC))
    cycle = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)

    assert [item.outcome.value for item in fresh.decisions] == [
        "skipped_not_stale",
        "skipped_unreadable",
        "skipped_not_stale",
    ]
    assert [(item.synapse_id, item.outcome.value) for item in cycle.decisions] == [
        (higher, "applied"),
        (synapse_id, "skipped_unreadable"),
        (lower, "applied"),
    ]
    assert (cycle.decisions[1].q_after, cycle.decisions[1].q_composite_after) == (None, None)
    assert _sql(sqlite_store, "SELECT * FROM synapses WHERE id = ?", synapse_id) == before
    rows = {row["id"]: row for row in await _rows(sqlite_store)}
    assert [rows[peer]["q_action"] for peer in (higher, lower)] == [0.725, 0.6]

    _ = await sqlite_store.update_synapse_q(
        tenant_id=TENANT,
        synapse_id=synapse_id,
        q_action=0.1,
        metadata_patch={aging.value: []},
        idempotency_key="event",
    )
    rewarded = next(row for row in await _rows(sqlite_store) if row["id"] == synapse_id)
    assert rewarded["q_action"] == 0.1
    assert rewarded["metadata"] == {
        "kept": 1,
        aging.value: ledger,
        "processed_reward_events": ["event"],
    }


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("ledger", MALFORMED_LEDGERS)
@pytest.mark.asyncio
async def test_unreadable_reward_ledger_rejects_the_reward_batch_but_not_aging(
    sqlite_store: SqliteBrainStore, ledger: JsonValue
) -> None:
    reward = SynapseQIdempotencyLedger.REWARD
    healthy = await _record(sqlite_store, q=0.95)
    synapse_id = await _record(sqlite_store)
    _damage(sqlite_store, synapse_id, reward, ledger)
    before = await _rows(sqlite_store)

    with pytest.raises(SynapseDataContractError, match=f"{reward.value} must be a list"):
        _ = await sqlite_store.apply_synapse_q_updates(
            tenant_id=TENANT,
            updates=[
                SynapseQUpdateCommand(synapse_id=item, q_action=0.1, idempotency_key="event")
                for item in (healthy, synapse_id)
            ],
        )
    assert await _rows(sqlite_store) == before

    cycle = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER
    )
    _ = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, metadata_patch={"note": "x", reward.value: []}
    )
    assert [item.outcome.value for item in cycle.decisions] == ["applied", "applied"]
    rows = {row["id"]: row for row in await _rows(sqlite_store)}
    assert rows[synapse_id]["metadata"] == {
        "kept": 1,
        "note": "x",
        reward.value: ledger,
        "processed_aging_windows": [cycle.window_key],
    }
    assert [rows[item]["q_action"] for item in (healthy, synapse_id)] == [0.725, 0.7]


@pytest.mark.parametrize(
    ("instant", "window_seconds", "start"),
    [
        ("1969-12-31T22:59:59.999999+00:00", WINDOW, -7_200),
        ("1969-12-31T23:00:00+00:00", WINDOW, -3_600),
        ("1969-12-31T23:59:59.999999+00:00", WINDOW, -3_600),
        ("1970-01-01T04:59:59.999999+05:00", WINDOW, -3_600),
        ("1970-01-01T00:00:00+00:00", WINDOW, 0),
        ("1970-01-01T00:00:00.000001+00:00", WINDOW, 0),
        ("9999-12-31T23:59:59.999999+00:00", 1, 253_402_300_799),
    ],
)
def test_window_start_is_an_exact_floor(instant: str, window_seconds: int, start: int) -> None:
    key = compute_aging_window_key(datetime.fromisoformat(instant), window_seconds)

    assert key == f"synapse-aging:{window_seconds}:{start}"


@pytest.mark.parametrize("window_seconds", [0, -1])
def test_window_below_one_second_is_rejected(window_seconds: int) -> None:
    with pytest.raises(BrainValidationError, match="at least 1 second"):
        _ = compute_aging_window_key(LATER, window_seconds)


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_cycles_on_both_sides_of_the_epoch_age_separately(
    sqlite_store: SqliteBrainStore,
) -> None:
    _ = await _record(sqlite_store)
    service = BrainService(storage=sqlite_store)

    outcomes: list[str] = []
    for instant in (
        "1969-12-31T23:59:59.999999+00:00",
        "1970-01-01T04:00:00+05:00",
        "1970-01-01T00:00:00+00:00",
    ):
        # Each write stamps the wall clock, which is never stale in 1970.
        _ = _sql(sqlite_store, "UPDATE synapses SET updated_at = '1969-01-01T00:00:00+00:00'")
        cycle = await service.run_synapse_aging_cycle(
            tenant_id=TENANT, now=datetime.fromisoformat(instant)
        )
        outcomes += [item.outcome.value for item in cycle.decisions]

    assert outcomes == ["applied", "skipped_already_aged", "applied"]
    row = (await _rows(sqlite_store))[0]
    assert row["q_action"] == 0.6
    assert row["metadata"] == {
        "processed_aging_windows": ["synapse-aging:3600:-3600", "synapse-aging:3600:0"]
    }


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_invalid_input_and_malformed_rows_fail_closed(
    sqlite_store: SqliteBrainStore, tmp_path: Path
) -> None:
    synapse_id = await _record(sqlite_store)
    service = BrainService(storage=sqlite_store)
    with pytest.raises(BrainValidationError, match="at least 1"):
        _ = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER, limit=0)
    with pytest.raises(BrainValidationError, match="timezone-aware"):
        _ = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER.replace(tzinfo=None))
    with pytest.raises(ValidationError, match="q_composite"):
        _ = UpdateSynapseQPayload.model_validate(
            {"synapse_id": synapse_id, "event_id": "aging", "q_composite": 0.9}
        )
    with pytest.raises(ValidationError, match="q_composite"):
        _ = SynapseQUpdateCommand.model_validate({"synapse_id": synapse_id, "q_composite": 0.9})
    with pytest.raises(ValidationError, match="requires an idempotency_key"):
        _ = SynapseQUpdateCommand(
            synapse_id=synapse_id, idempotency_ledger=SynapseQIdempotencyLedger.AGING
        )
    with pytest.raises(ValidationError, match="review_id or event_id"):
        _ = UpdateSynapseQPayload(synapse_id=synapse_id, event_id="", q_action=0.9)

    with closing(sqlite3.connect(tmp_path / "brain.sqlite3")) as db:
        _ = db.execute("UPDATE synapses SET q_action = 9e999 WHERE id = ?", (synapse_id,))
        db.commit()
    with pytest.raises(SynapseDataContractError, match="finite Q-value"):
        _ = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("aging_stale_after_seconds", 59),
        ("aging_decay_factor", 0.0),
        ("aging_decay_factor", 1.0),
        ("aging_neutral_q", 1.1),
        ("aging_neutral_q", float("nan")),
        ("aging_idempotency_window_seconds", 59),
        ("aging_max_candidates_per_cycle", 0),
        ("aging_max_candidates_per_cycle", 1_001),
    ],
)
def test_config_rejects_out_of_bounds_aging_policy(field: str, value: float) -> None:
    with pytest.raises(ValidationError, match=field):
        _ = SynapsesConfig.model_validate({field: value})


def test_config_loads_yaml_with_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "brain.yaml"
    _ = path.write_text(
        "synapses:\n  enabled: true\n  aging_enabled: false\n  aging_decay_factor: 0.8\n"
        "  aging_neutral_q: 0.4\n  aging_stale_after_seconds: 900\n"
        "  aging_idempotency_window_seconds: 300\n  aging_max_candidates_per_cycle: 9\n",
        encoding="utf-8",
    )
    from_yaml = load_config(str(path)).synapses
    for name, value in (
        ("ENABLED", "true"),
        ("DECAY_FACTOR", "0.7"),
        ("NEUTRAL_Q", "0.3"),
        ("STALE_AFTER_SECONDS", "600"),
        ("IDEMPOTENCY_WINDOW_SECONDS", "120"),
        ("MAX_CANDIDATES_PER_CYCLE", "7"),
    ):
        monkeypatch.setenv(f"CU_BRAIN_SYNAPSES_AGING_{name}", value)

    from_env = load_config(str(path)).synapses

    assert (from_yaml.aging_enabled, from_env.aging_enabled) == (False, True)
    assert [SynapseAgingPolicy.from_config(loaded) for loaded in (from_yaml, from_env)] == [
        SynapseAgingPolicy(
            stale_after_seconds=900,
            decay_factor=0.8,
            neutral_q=0.4,
            idempotency_window_seconds=300,
            max_candidates_per_cycle=9,
        ),
        SynapseAgingPolicy(
            stale_after_seconds=600,
            decay_factor=0.7,
            neutral_q=0.3,
            idempotency_window_seconds=120,
            max_candidates_per_cycle=7,
        ),
    ]


EXACT = "0.1234567890123456789012345"


def _braced(value: str) -> str:
    return f"{{{value}}}"


def _hex(value: str) -> str:
    return UUID(value).hex


def _urn(value: str) -> str:
    return f"urn:uuid:{value}"


def _sql(store: SqliteBrainStore, statement: str, *params: object) -> list[tuple[object, ...]]:
    with store.get_sqlite_connection() as db:
        return [tuple(row) for row in db.execute(statement, params).fetchall()]


type ApplyOnce = Callable[[SqliteBrainStore, str, float], Awaitable[tuple[str, object]]]


async def _age_once(store: SqliteBrainStore, _synapse_id: str, _q: float) -> tuple[str, object]:
    cycle = await BrainService(storage=store).run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)
    return compute_aging_window_key(LATER, WINDOW), cycle.decisions[0].outcome.value


async def _reward_once(store: SqliteBrainStore, synapse_id: str, q: float) -> tuple[str, object]:
    row = await store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=q, idempotency_key="ev-1"
    )
    return "ev-1", row and row["q_action"]


KEYED_WRITES = pytest.mark.parametrize(
    ("ledger", "apply_once", "outcomes"),
    [
        (SynapseQIdempotencyLedger.AGING, _age_once, ["applied", "skipped_already_aged"]),
        (SynapseQIdempotencyLedger.REWARD, _reward_once, [0.7, 0.7]),
    ],
    ids=["aging", "reward"],
)


async def _apply_twice(
    store: SqliteBrainStore, apply_once: ApplyOnce, synapse_id: str
) -> tuple[str, list[object], list[JsonDict]]:
    """Repeat one keyed write; return its key, both outcomes and the row after each."""
    key, first = await apply_once(store, synapse_id, 0.7)
    applied = await _rows(store)
    _, second = await apply_once(store, synapse_id, 0.1)
    return key, [first, second], [*applied, *await _rows(store)]


@pytest.mark.usefixtures("configure")
@KEYED_WRITES
@pytest.mark.asyncio
async def test_sqlite_receipt_ignores_recorded_lookalike_keys(
    sqlite_store: SqliteBrainStore,
    ledger: SynapseQIdempotencyLedger,
    apply_once: ApplyOnce,
    outcomes: list[object],
) -> None:
    siblings: JsonDict = {
        f"{ledger.value}\0other": "untouched",
        f"{ledger.value}\0": "untouched-nul",
        "count": 9_007_199_254_740_993,
        "note": "keep",
    }
    synapse_id = as_str((await _storage_record(sqlite_store, siblings))["id"])

    key, reported, (applied, replayed) = await _apply_twice(sqlite_store, apply_once, synapse_id)

    assert reported == outcomes
    assert applied["metadata"] == {**siblings, ledger.value: [key]}
    assert (applied["q_action"], replayed) == (0.7, applied)


@pytest.mark.usefixtures("configure")
@KEYED_WRITES
@pytest.mark.parametrize(
    ("stored", "history", "sibling"),
    [
        (r'{"LEDGER\u0000x": "keep", "LEDGER": ["old"]}', ["old"], "LEDGER\0x"),
        ('{"LEDGER": ["first"], "LEDGER": [], "sibling": "keep"}', [], "sibling"),
        ('{"LEDGER": "bad", "LEDGER": [], "sibling": "keep"}', [], "sibling"),
        (r'{"\u0070rocessedTAIL": ["old"], "sibling": "keep"}', ["old"], "sibling"),
        ('{"$.LEDGER": "keep", "LEDGER": ["old"]}', ["old"], "$.LEDGER"),
        ('{"LEDGER[0]": "keep"}', [], "LEDGER[0]"),
    ],
    ids=["nul-before-real", "duplicate", "duplicate-bad-first", "escaped", "path", "index"],
)
@pytest.mark.asyncio
async def test_sqlite_receipt_lands_on_the_key_the_reader_sees(
    sqlite_store: SqliteBrainStore,
    ledger: SynapseQIdempotencyLedger,
    apply_once: ApplyOnce,
    outcomes: list[object],
    stored: str,
    history: list[str],
    sibling: str,
) -> None:
    synapse_id = await _record(sqlite_store)
    metadata = stored.replace("LEDGER", ledger.value)
    metadata = metadata.replace("TAIL", ledger.value.removeprefix("processed"))
    _ = _sql(sqlite_store, "UPDATE synapses SET metadata = ?", metadata)

    key, reported, (applied, replayed) = await _apply_twice(sqlite_store, apply_once, synapse_id)

    assert reported == outcomes
    assert applied["metadata"] == {
        sibling.replace("LEDGER", ledger.value): "keep",
        ledger.value: [*history, key],
    }
    assert (applied["q_action"], replayed) == (0.7, applied)


async def _patch_once(store: SqliteBrainStore, synapse_id: str, _q: float) -> tuple[str, object]:
    await _storage_edit(store, synapse_id, {"patched": ["patch"]})
    return "patch", None


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    ("apply_once", "written"),
    [
        (_age_once, "processed_aging_windows"),
        (_reward_once, "processed_reward_events"),
        (_patch_once, "patched"),
    ],
)
@pytest.mark.asyncio
async def test_sqlite_rewrites_metadata_only_when_a_write_changes_it(
    sqlite_store: SqliteBrainStore, apply_once: ApplyOnce, written: str
) -> None:
    synapse_id = await _record(sqlite_store)
    text = f'{{"exact": {EXACT}, "gone": null, "count": 9007199254740993, "deep": {{"a": [1]}}}}'
    _ = _sql(sqlite_store, "UPDATE synapses SET metadata = ?", text)

    _ = await sqlite_store.update_synapse_q(
        tenant_id=TENANT,
        synapse_id=synapse_id,
        q_action=0.8,
        fault_class=AGENT_FAULT,
        status="confirmed",
    )
    assert _sql(sqlite_store, "SELECT metadata FROM synapses") == [(text,)]

    key, _ = await apply_once(sqlite_store, synapse_id, 0.7)

    # A rewrite stores decoded values, so digits beyond a 64-bit float are rounded.
    assert (await _rows(sqlite_store))[0]["metadata"] == {
        "exact": float(EXACT),
        "gone": None,
        "count": 9_007_199_254_740_993,
        "deep": {"a": [1]},
        written: [key],
    }


async def _storage_edit(store: SqliteBrainStore, synapse_id: str, patch: JsonDict) -> None:
    assert await store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, metadata_patch=patch
    )


def _authenticate(patch: pytest.MonkeyPatch) -> None:
    """Hand the handler a write token; the transport seam has its own in-process suite."""
    token = ContextToken(
        token_id="writer", permissions=(Permissions.MEMORY_WRITE,), allowed_tenants=(TENANT,)
    )

    def extract(_context: grpc.ServicerContext) -> ContextToken:
        return token

    patch.setattr(synapse_handlers, "extract_token_from_context", extract)


async def _rpc_edit(
    store: SqliteBrainStore, synapse_id: str, patch: JsonDict, **fields: JsonValue
) -> None:
    request = ContextUnit(payload={"synapse_id": synapse_id, "metadata": patch, **fields})
    _ = await BrainService(storage=store).UpdateSynapseQ(
        request.to_protobuf(contextunit_pb2), create_autospec(grpc.ServicerContext)
    )


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    ("provenance", "ledger"),
    [
        ({}, {}),
        ({"review_id": ""}, {}),
        ({"event_id": ""}, {"processed_reward_events": [""]}),
        ({"review_id": "review", "event_id": "event"}, {"processed_reward_events": ["review"]}),
    ],
)
@pytest.mark.asyncio
async def test_rpc_provenance_selects_the_ledger_key(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
    provenance: JsonDict,
    ledger: JsonDict,
) -> None:
    _authenticate(monkeypatch)
    synapse_id = await _record(sqlite_store)

    await _rpc_edit(sqlite_store, synapse_id, {"note": "x"}, **provenance)

    assert (await _rows(sqlite_store))[0]["metadata"] == {"note": "x", **ledger}


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("edit", [_storage_edit, _rpc_edit], ids=["storage", "rpc"])
@pytest.mark.parametrize("ledger", [[], ["forged"], None, "corrupt"])
@pytest.mark.asyncio
async def test_metadata_edit_cannot_reopen_an_aged_window(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
    edit: Callable[[SqliteBrainStore, str, JsonDict], Awaitable[None]],
    ledger: JsonValue,
) -> None:
    _authenticate(monkeypatch)
    synapse_id = await _record(sqlite_store)
    service = BrainService(storage=sqlite_store)
    first = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)

    _ = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=0.6, idempotency_key="event"
    )
    await edit(
        sqlite_store,
        synapse_id,
        {"note": "x", "processed_reward_events": ledger, "processed_aging_windows": ledger},
    )
    reward = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=0.1, idempotency_key="event"
    )
    replay = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)

    assert [item.outcome.value for item in replay.decisions] == ["skipped_already_aged"]
    row = (await _rows(sqlite_store))[0]
    assert reward is not None
    assert reward["q_action"] == row["q_action"] == 0.6
    assert row["metadata"] == {
        "note": "x",
        "processed_reward_events": ["event"],
        "processed_aging_windows": [first.window_key],
    }


async def _storage_reward(store: SqliteBrainStore, synapse_id: str, key: str) -> None:
    _ = await store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=0.4, idempotency_key=key
    )


async def _event_reward(store: SqliteBrainStore, synapse_id: str, key: str) -> None:
    await _rpc_edit(store, synapse_id, {}, q_action=0.4, event_id=key)


async def _review_reward(store: SqliteBrainStore, synapse_id: str, key: str) -> None:
    await _rpc_edit(store, synapse_id, {}, q_action=0.4, review_id=key)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("reward", [_storage_reward, _event_reward, _review_reward])
@pytest.mark.parametrize("reward_first", [True, False])
@pytest.mark.asyncio
async def test_reward_and_aging_with_one_key_never_replay_each_other(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
    reward: Callable[[SqliteBrainStore, str, str], Awaitable[None]],
    reward_first: bool,
) -> None:
    _authenticate(monkeypatch)
    synapse_id = await _record(sqlite_store)
    service = BrainService(storage=sqlite_store)
    key = compute_aging_window_key(LATER, WINDOW)

    if reward_first:
        await reward(sqlite_store, synapse_id, key)
    cycle = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)
    if not reward_first:
        await reward(sqlite_store, synapse_id, key)

    assert [item.outcome.value for item in cycle.decisions] == ["applied"]
    settled = await _rows(sqlite_store)
    assert settled[0]["q_action"] == (0.45 if reward_first else 0.4)
    assert settled[0]["metadata"] == {
        "processed_reward_events": [key],
        "processed_aging_windows": [key],
    }
    await reward(sqlite_store, synapse_id, key)
    replay = await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)
    assert [item.outcome.value for item in replay.decisions] == ["skipped_already_aged"]
    assert await _rows(sqlite_store) == settled


async def _rpc_record(store: SqliteBrainStore, metadata: JsonDict) -> JsonDict:
    request = ContextUnit(
        payload={"agent_id": "agent", "action_type": "tool_call", "metadata": metadata}
    )
    response = await BrainService(storage=store).RecordSynapse(
        request.to_protobuf(contextunit_pb2), create_autospec(grpc.ServicerContext)
    )
    payload = ContextUnit.from_protobuf(response).payload
    assert is_json_dict(payload)
    return payload


async def _storage_record(store: SqliteBrainStore, metadata: JsonDict) -> JsonDict:
    return await store.record_synapse(
        tenant_id=TENANT, agent_id="agent", action_type="tool_call", q_action=0.9, metadata=metadata
    )


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("record", [_storage_record, _rpc_record], ids=["storage", "rpc"])
@pytest.mark.asyncio
async def test_initial_metadata_keeps_reward_history_but_cannot_claim_aging(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
    record: Callable[[SqliteBrainStore, JsonDict], Awaitable[JsonDict]],
) -> None:
    _authenticate(monkeypatch)
    key = compute_aging_window_key(LATER, WINDOW)
    history: JsonDict = {"note": "x", "processed_reward_events": [key]}

    recorded = await record(sqlite_store, {**history, "processed_aging_windows": [key]})
    stored = (await _rows(sqlite_store))[0]
    _ = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=as_str(recorded["id"]), q_action=0.9, idempotency_key="event"
    )
    cycle = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER
    )
    replayed = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=as_str(recorded["id"]), q_action=0.1, idempotency_key=key
    )

    assert recorded["metadata"] == stored["metadata"] == history
    assert [item.outcome.value for item in cycle.decisions] == ["applied"]
    assert replayed is not None
    assert replayed["q_action"] == 0.7


@pytest.mark.parametrize(("key", "expected"), [(None, None), ("event", ["event"]), ("", [""])])
@pytest.mark.asyncio
async def test_caller_cannot_forge_a_ledger_on_a_fresh_row(
    sqlite_store: SqliteBrainStore, key: str | None, expected: JsonValue
) -> None:
    synapse_id = await _record(sqlite_store)

    patches: list[JsonDict] = [
        {"processed_reward_events": ["forged"], "processed_aging_windows": ["forged"]},
        {"note": "x"},
    ]
    for patch in patches:
        _ = await sqlite_store.update_synapse_q(
            tenant_id=TENANT, synapse_id=synapse_id, metadata_patch=patch, idempotency_key=key
        )

    metadata = (await _rows(sqlite_store))[0]["metadata"]
    # A keyed second call is a replay, so its note is not written.
    assert metadata == (
        {"note": "x"} if expected is None else {"processed_reward_events": expected}
    )


@pytest.mark.parametrize("key", ["", "event"])
@pytest.mark.asyncio
async def test_repeated_key_replays_even_when_empty(
    sqlite_store: SqliteBrainStore, key: str
) -> None:
    synapse_id = await _record(sqlite_store)

    first, second = [
        await sqlite_store.update_synapse_q(
            tenant_id=TENANT, synapse_id=synapse_id, q_action=q, idempotency_key=key
        )
        for q in (0.7, 0.6)
    ]

    assert first is not None
    assert first["q_action"] == 0.7
    assert second == first
    assert (await _rows(sqlite_store))[0]["metadata"] == {"processed_reward_events": [key]}


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("spelling", [str.upper, _braced, _hex, _urn])
@pytest.mark.asyncio
async def test_sqlite_row_is_addressed_by_its_stored_id_spelling(
    sqlite_store: SqliteBrainStore, spelling: Callable[[str], str]
) -> None:
    lower = await _record(sqlite_store)
    durable = spelling(lower)
    _ = _sql(sqlite_store, "UPDATE synapses SET id = ?", durable)

    cycle = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER
    )
    updated = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=durable, q_action=0.3
    )

    assert [(item.synapse_id, item.outcome.value) for item in cycle.decisions] == [
        (durable, "applied")
    ]
    assert updated is not None
    assert (updated["id"], updated["q_action"]) == (durable, 0.3)
    for absent in (lower, f" {durable} ", "not-a-uuid", ""):
        assert (
            await sqlite_store.update_synapse_q(tenant_id=TENANT, synapse_id=absent, q_action=0.1)
            is None
        )


@pytest.mark.asyncio
async def test_sqlite_batch_keeps_differently_spelled_ids_apart(
    sqlite_store: SqliteBrainStore,
) -> None:
    lower = str(UUID(int=0xABC))
    for spelling in (lower, lower.upper()):
        recorded = await _record(sqlite_store)
        _ = _sql(sqlite_store, "UPDATE synapses SET id = ? WHERE id = ?", spelling, recorded)

    receipts = await sqlite_store.apply_synapse_q_updates(
        tenant_id=TENANT,
        updates=[
            SynapseQUpdateCommand(synapse_id=lower, q_action=0.1),
            SynapseQUpdateCommand(synapse_id=lower.upper(), q_action=0.2),
        ],
    )

    assert [receipt.synapse_id for receipt in receipts] == [lower, lower.upper()]
    assert {row["id"]: row["q_action"] for row in await _rows(sqlite_store)} == {
        lower: 0.1,
        lower.upper(): 0.2,
    }


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize(
    "updated_at",
    ["20261201T000000+0000", "2026-12-01T00:00:00Z", "2026-12-01T05:00:00+05:00"],
)
@pytest.mark.asyncio
async def test_every_readable_timestamp_spelling_ages(
    sqlite_store: SqliteBrainStore, updated_at: str
) -> None:
    _ = await _record(sqlite_store)
    _ = _sql(sqlite_store, "UPDATE synapses SET updated_at = ?", updated_at)

    cycle = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER
    )

    assert [item.outcome.value for item in cycle.decisions] == ["applied"]
    fence = SynapseQUpdateFence(
        expected_updated_at=datetime.fromisoformat(updated_at),
        expected_q_action=0.9,
        expected_q_hypothesis=0.9,
        expected_q_relevance=0.9,
        expected_status="active",
        expected_fault_class=None,
    )
    assert fence.expected_updated_at == datetime(2026, 12, 1, tzinfo=UTC)


@pytest.mark.parametrize("updated_at", ["2026-12-01T00:00:00", "yesterday"])
@pytest.mark.asyncio
async def test_fence_rejects_an_unanchored_timestamp(
    sqlite_store: SqliteBrainStore, updated_at: str
) -> None:
    _ = await _record(sqlite_store)
    row = {**(await _rows(sqlite_store))[0], "updated_at": updated_at}

    with pytest.raises(SynapseDataContractError, match="offset timestamp"):
        _ = SynapseQUpdateFence.from_row(row)


@pytest.mark.usefixtures("configure")
@pytest.mark.parametrize("order", [(1, 2), (2, 1)])
@pytest.mark.parametrize(
    ("lower_time", "higher_time", "winner"),
    [
        ("2026-12-01T00:00:00+00:00", "2026-12-01T00:00:00+00:00", 1),
        ("2026-12-01T00:00:00+00:00", "2026-12-01T05:00:00+05:00", 1),
        ("2026-11-30T19:00:00-05:00", "2026-12-01T00:00:00Z", 1),
        ("20261201T000000+0000", "2026-12-01 00:00:00+00:00", 1),
        ("2026-12-01T00:00:00.5+00:00", "2026-12-01T00:00:00.500000+00:00", 1),
        ("2026-12-01T04:00:00+05:00", "2026-12-01T00:00:00+00:00", 2),
    ],
)
@pytest.mark.asyncio
async def test_cap_boundary_ranks_by_instant_then_id(
    sqlite_store: SqliteBrainStore,
    order: tuple[int, int],
    lower_time: str,
    higher_time: str,
    winner: int,
) -> None:
    for number in order:
        recorded = await _record(sqlite_store)
        _ = _sql(
            sqlite_store,
            "UPDATE synapses SET id = ?, updated_at = ? WHERE id = ?",
            str(UUID(int=number)),
            lower_time if number == 1 else higher_time,
            recorded,
        )

    cycle = await BrainService(storage=sqlite_store).run_synapse_aging_cycle(
        tenant_id=TENANT, now=LATER, limit=1
    )

    assert [item.synapse_id for item in cycle.decisions] == [str(UUID(int=winner))]


@pytest.mark.parametrize("updated_at", ["not-a-timestamp", "2026-12-01T00:00:00"])
@pytest.mark.asyncio
async def test_query_rejects_an_unreadable_timestamp(
    sqlite_store: SqliteBrainStore, updated_at: str
) -> None:
    _ = await _record(sqlite_store)
    _ = _sql(sqlite_store, "UPDATE synapses SET updated_at = ?", updated_at)

    with pytest.raises(SynapseDataContractError, match="updated_at must be an offset timestamp"):
        _ = await _rows(sqlite_store)


@pytest.mark.asyncio
async def test_query_reports_other_database_errors_unchanged(
    sqlite_store: SqliteBrainStore,
) -> None:
    _ = await _record(sqlite_store)
    _ = _sql(sqlite_store, "ALTER TABLE synapses RENAME TO moved")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        _ = await _rows(sqlite_store)


@pytest.mark.asyncio
async def test_update_leaves_every_other_column_alone(sqlite_store: SqliteBrainStore) -> None:
    synapse_id = await _record(sqlite_store, fault_class=AGENT_FAULT, status="confirmed")
    _ = _sql(sqlite_store, "UPDATE synapses SET created_at = 'legacy', client_id = 'client'")
    writable = {"q_action", "q_composite", "updated_at"}
    columns = [
        str(row[1])
        for row in _sql(sqlite_store, "PRAGMA table_info(synapses)")
        if row[1] not in writable
    ]
    before = _sql(sqlite_store, f"SELECT {', '.join(columns)} FROM synapses")

    updated = await sqlite_store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=0.1
    )

    assert updated is not None
    assert updated["q_composite"] == q_composite(0.1, 0.9, 0.9)
    assert _sql(sqlite_store, f"SELECT {', '.join(columns)} FROM synapses") == before


@dataclass
class _ScriptedPostgres:
    """Answer the one resolving and locking read as scripted and echo the bulk write."""

    rows: list[dict[str, object]]
    resolved: list[str]
    held: Sequence[str] = ()
    after_wait: list[dict[str, object]] | None = None
    statements: list[str] = field(default_factory=list)
    parameters: list[Mapping[str, object]] = field(default_factory=list)

    async def fetch(
        self, _conn: object, query: str, params: Mapping[str, object]
    ) -> list[dict[str, object]]:
        self.statements.append(" ".join(query.split()))
        self.parameters.append(params)
        if "unnest" in query:
            if "FOR " in query and self.after_wait is not None:
                self.rows = self.after_wait
            locked = {row["id"]: row for row in self.rows}
            return [
                {
                    "requested_id": item,
                    "stored": item in locked or item in self.held,
                    **locked.get(item, dict.fromkeys(_lock_row(item))),
                }
                for item in self.resolved
            ]
        if "UPDATE synapses" not in query:
            return self.rows
        fields = ("id", "q_action", "q_hypothesis", "q_relevance", "q_composite", "updated_at")
        return [{name: row[name] for name in fields} for row in self.rows]

    @property
    def locks(self) -> list[str]:
        """Return the lock clause of every read, empty for a read without locks."""
        reads = [text for text in self.statements if "unnest" in text]
        return [text.split("ORDER BY id", 1)[1].split(")", 1)[0].strip() for text in reads]

    @property
    def batch(self) -> object:
        written = self.parameters[-1]["batch"]
        return written.obj if isinstance(written, Jsonb) else None


def _lock_row(synapse_id: str, **changes: object) -> dict[str, object]:
    return {
        "id": synapse_id,
        "q_action": 0.9,
        "q_hypothesis": 0.9,
        "q_relevance": 0.9,
        "q_composite": 0.9,
        "updated_at": "2026-12-01T00:00:00+00:00",
        "fault_class": None,
        "status": "active",
        "metadata_type": "object",
        "has_processed_reward_events": False,
        "processed_reward_events": None,
        "has_processed_aging_windows": False,
        "processed_aging_windows": None,
        **changes,
    }


def _scripted_store(
    patch: pytest.MonkeyPatch,
    rows: list[dict[str, object]],
    resolved: list[str],
    held: Sequence[str] = (),
) -> tuple[PostgresBrainStore, _ScriptedPostgres]:
    scripted = _ScriptedPostgres(rows, resolved, held)
    store = PostgresBrainStore(dsn="postgresql://unused")

    @asynccontextmanager
    async def connection() -> AsyncGenerator[None]:
        yield

    async def tenant_connection(tenant_id: str) -> object:
        assert tenant_id == TENANT
        return connection()

    patch.setattr(store, "tenant_connection", tenant_connection)
    patch.setattr(postgres_synapses, "fetch_all_normalized", scripted.fetch)
    return store, scripted


def _dispositions(receipts: Sequence[SynapseQUpdateReceipt]) -> list[tuple[str, str]]:
    return [(item.synapse_id, item.disposition.value) for item in receipts]


@pytest.mark.asyncio
async def test_postgres_update_locks_narrowly_and_merges_metadata_in_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = [str(UUID(int=number)) for number in range(1, 6)]
    rows = [
        _lock_row(ids[0]),
        _lock_row(ids[1], has_processed_reward_events=True, processed_reward_events=["old"]),
        _lock_row(ids[2], has_processed_reward_events=True, processed_reward_events=[""]),
        _lock_row(ids[4], has_processed_reward_events=True, processed_reward_events=["window"]),
    ]
    store, scripted = _scripted_store(monkeypatch, rows, ids)
    receipts = await store.apply_synapse_q_updates(
        tenant_id=TENANT,
        updates=[
            SynapseQUpdateCommand(synapse_id=ids[0], q_action=7.0),
            SynapseQUpdateCommand(
                synapse_id=ids[1],
                metadata_patch={
                    "note": None,
                    "processed_reward_events": [],
                    "processed_aging_windows": [],
                },
                idempotency_key="",
            ),
            SynapseQUpdateCommand(synapse_id=ids[2], q_action=0.1, idempotency_key=""),
            SynapseQUpdateCommand(synapse_id=ids[3], q_action=0.1),
            SynapseQUpdateCommand(
                synapse_id=ids[4],
                q_action=0.1,
                idempotency_key="window",
                idempotency_ledger=SynapseQIdempotencyLedger.AGING,
            ),
        ],
    )

    assert _dispositions(receipts) == [
        (ids[0], "applied"),
        (ids[1], "applied"),
        (ids[2], "replayed"),
        (ids[3], "missing"),
        (ids[4], "applied"),
    ]
    lock, write = scripted.statements
    assert lock == (
        "WITH locked AS ( SELECT id, q_action, q_hypothesis, q_relevance, q_composite, updated_at, fault_class, "
        "status, jsonb_typeof(metadata) AS metadata_type, "
        "metadata ? 'processed_reward_events' AS has_processed_reward_events, "
        "metadata->'processed_reward_events' AS processed_reward_events, "
        "metadata ? 'processed_aging_windows' AS has_processed_aging_windows, "
        "metadata->'processed_aging_windows' AS processed_aging_windows FROM synapses "
        "WHERE tenant_id = %(tenant_id)s AND id = ANY(%(synapse_ids)s::uuid[]) "
        "ORDER BY id FOR NO KEY UPDATE ) "
        "SELECT t.id::text AS requested_id, EXISTS ( SELECT 1 FROM synapses AS s "
        "WHERE s.tenant_id = %(tenant_id)s AND s.id = t.id ) AS stored, locked.* "
        "FROM unnest(%(synapse_ids)s::uuid[]) WITH ORDINALITY AS t(id, ord) "
        "LEFT JOIN locked ON locked.id = t.id ORDER BY t.ord"
    )
    assert write.partition(" FROM jsonb_to_recordset")[0] == (
        "UPDATE synapses AS s SET q_action = COALESCE(batch.q_action, s.q_action), "
        "q_hypothesis = COALESCE(batch.q_hypothesis, s.q_hypothesis), "
        "q_relevance = COALESCE(batch.q_relevance, s.q_relevance), "
        "fault_class = COALESCE(batch.fault_class, s.fault_class), "
        "status = COALESCE(batch.status, s.status), "
        "metadata = CASE WHEN jsonb_typeof(batch.metadata_patch) = 'object' "
        "THEN s.metadata || batch.metadata_patch ELSE s.metadata END "
        "|| CASE WHEN batch.idempotency_key IS NULL THEN '{}'::jsonb "
        "ELSE jsonb_build_object( batch.idempotency_ledger, "
        "COALESCE(s.metadata->batch.idempotency_ledger, '[]'::jsonb) "
        "|| to_jsonb(ARRAY[batch.idempotency_key]) ) END, updated_at = now()"
    )
    assert "WHERE s.id = batch.synapse_id AND s.tenant_id = %(tenant_id)s" in write
    assert [params["tenant_id"] for params in scripted.parameters] == [TENANT] * 2
    unset = dict.fromkeys(
        ("q_action", "q_hypothesis", "q_relevance", "fault_class", "status", "metadata_patch")
    )
    reward, aging = "processed_reward_events", "processed_aging_windows"
    assert scripted.batch == [
        {
            **unset,
            "synapse_id": row_id,
            **written,
            "idempotency_key": key,
            "idempotency_ledger": kind,
        }
        for row_id, written, key, kind in (
            (ids[0], {"q_action": 1.0}, None, reward),
            (ids[1], {"metadata_patch": {"note": None}}, "", reward),
            (ids[4], {"q_action": 0.1}, "window", aging),
        )
    ]


@pytest.mark.parametrize(
    ("ledger", "key", "locks", "held_outcome"),
    [
        (SynapseQIdempotencyLedger.AGING, "window", ["FOR UPDATE SKIP LOCKED"], "conflict"),
        (SynapseQIdempotencyLedger.REWARD, "event", ["", "FOR NO KEY UPDATE"], "missing"),
        (SynapseQIdempotencyLedger.REWARD, None, ["FOR NO KEY UPDATE"], "missing"),
    ],
    ids=["aging", "keyed-reward", "unkeyed-reward"],
)
@pytest.mark.asyncio
async def test_postgres_only_aging_skips_a_held_row_and_reports_it_as_a_conflict(
    monkeypatch: pytest.MonkeyPatch,
    ledger: SynapseQIdempotencyLedger,
    key: str | None,
    locks: list[str],
    held_outcome: str,
) -> None:
    """A reward waits, so a row absent from its locking read was deleted meanwhile."""
    held, absent, free = (str(UUID(int=number)) for number in range(1, 4))
    store, scripted = _scripted_store(
        monkeypatch, [_lock_row(free)], [held, absent, free], held=[held]
    )

    receipts = await store.apply_synapse_q_updates(
        tenant_id=TENANT,
        updates=[
            SynapseQUpdateCommand(
                synapse_id=synapse_id, q_action=0.1, idempotency_key=key, idempotency_ledger=ledger
            )
            for synapse_id in (held, absent, free)
        ],
    )

    assert _dispositions(receipts) == [
        (held, held_outcome),
        (absent, "missing"),
        (free, "applied"),
    ]
    assert [receipt.row is None for receipt in receipts] == [True, True, False]
    assert scripted.locks == locks
    assert len(scripted.statements) == len(locks) + 1


@pytest.mark.parametrize(
    ("stored", "after_wait", "locks"),
    [(["event"], ["event"], [""]), (["other"], ["other", "event"], ["", "FOR NO KEY UPDATE"])],
    ids=["committed-before", "committed-while-waiting"],
)
@pytest.mark.asyncio
async def test_postgres_replays_a_recorded_reward_without_a_lock_or_a_write(
    monkeypatch: pytest.MonkeyPatch, stored: list[str], after_wait: list[str], locks: list[str]
) -> None:
    """Only a reward that may still write waits, and it rechecks the ledger once it has."""
    synapse_id = str(UUID(int=1))
    seen, settled = (
        _lock_row(synapse_id, has_processed_reward_events=True, processed_reward_events=events)
        for events in (stored, after_wait)
    )
    store, scripted = _scripted_store(monkeypatch, [seen], [synapse_id])
    scripted.after_wait = [settled]

    row = await store.update_synapse_q(
        tenant_id=TENANT, synapse_id=synapse_id, q_action=0.1, idempotency_key="event"
    )

    assert row is not None
    assert (row["id"], row["q_action"]) == (synapse_id, 0.9)
    assert scripted.locks == locks
    assert len(scripted.statements) == len(locks)


@pytest.mark.usefixtures("configure")
@pytest.mark.asyncio
async def test_postgres_cycle_ages_a_held_synapse_once_its_peer_lets_go(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    synapse_id = await _record(sqlite_store)
    candidates = await _rows(sqlite_store)
    store, scripted = _scripted_store(monkeypatch, [], [synapse_id], held=[synapse_id])

    async def query(**_: object) -> list[JsonDict]:
        return candidates

    monkeypatch.setattr(store, "query_synapses", query)
    service = BrainService(storage=store)

    (skipped,) = (await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)).decisions
    assert (skipped.outcome.value, skipped.q_after) == ("skipped_conflict", None)
    assert len(scripted.statements) == 1

    scripted.rows = [_lock_row(synapse_id, updated_at=candidates[0]["updated_at"])]
    (aged,) = (await service.run_synapse_aging_cycle(tenant_id=TENANT, now=LATER)).decisions
    assert aged.outcome.value == "applied"


@pytest.mark.parametrize("ledger", MALFORMED_LEDGERS)
@pytest.mark.asyncio
async def test_postgres_batch_skips_an_unreadable_aging_ledger_and_writes_its_peer(
    monkeypatch: pytest.MonkeyPatch, ledger: JsonValue
) -> None:
    damaged, healthy = (str(UUID(int=number)) for number in (1, 2))
    rows = [
        _lock_row(damaged, has_processed_aging_windows=True, processed_aging_windows=ledger),
        _lock_row(healthy),
    ]
    store, scripted = _scripted_store(monkeypatch, rows, [damaged, healthy])

    receipts = await store.apply_synapse_q_updates(
        tenant_id=TENANT,
        updates=[
            SynapseQUpdateCommand(
                synapse_id=synapse_id,
                q_action=0.1,
                idempotency_key="window",
                idempotency_ledger=SynapseQIdempotencyLedger.AGING,
            )
            for synapse_id in (damaged, healthy)
        ],
    )

    assert _dispositions(receipts) == [(damaged, "unreadable"), (healthy, "applied")]
    batch = scripted.batch
    assert is_object_list(batch)
    assert [item["synapse_id"] for item in batch if is_json_dict(item)] == [healthy]


@pytest.mark.parametrize("spelling", [str.upper, _braced, _hex, _urn])
@pytest.mark.asyncio
async def test_postgres_receives_the_id_spelling_unchanged_and_uses_its_answer(
    monkeypatch: pytest.MonkeyPatch, spelling: Callable[[str], str]
) -> None:
    lower = str(UUID(int=0xABC))
    other = SynapseQUpdateCommand(synapse_id=spelling(lower), q_action=0.2)
    store, scripted = _scripted_store(monkeypatch, [_lock_row(lower)], [lower])

    receipts = await store.apply_synapse_q_updates(tenant_id=TENANT, updates=[other])

    assert _dispositions(receipts) == [(lower, "applied")]
    assert scripted.parameters[0]["synapse_ids"] == [spelling(lower)]
    batch = scripted.batch
    assert is_object_list(batch)
    assert [item["synapse_id"] for item in batch if is_json_dict(item)] == [lower]

    store, scripted = _scripted_store(monkeypatch, [_lock_row(lower)], [lower, lower])
    with pytest.raises(BrainValidationError, match="must not repeat"):
        _ = await store.apply_synapse_q_updates(
            tenant_id=TENANT,
            updates=[SynapseQUpdateCommand(synapse_id=lower, q_action=0.1), other],
        )
    assert len(scripted.statements) == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"metadata_type": "array"}, "metadata must be a JSON object"),
        ({"has_processed_reward_events": True}, "processed_reward_events"),
        (
            {"has_processed_reward_events": True, "processed_reward_events": ["event", 1]},
            "processed_reward_events",
        ),
        ({"q_relevance": float("nan")}, "finite Q-value"),
        ({"q_composite": 2.0}, "finite Q-value"),
        ({"status": None}, "status must be a string"),
        ({"fault_class": 1}, "fault_class must be a string"),
        ({"extra": 1}, "key set"),
    ],
)
@pytest.mark.asyncio
async def test_malformed_lock_row_is_rejected_before_any_write(
    monkeypatch: pytest.MonkeyPatch, changes: dict[str, object], message: str
) -> None:
    synapse_id = str(uuid4())
    command = SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.1, idempotency_key="event")
    store, scripted = _scripted_store(monkeypatch, [_lock_row(synapse_id, **changes)], [synapse_id])

    with pytest.raises(SynapseDataContractError, match=message):
        _ = await store.apply_synapse_q_updates(tenant_id=TENANT, updates=[command])
    assert len(scripted.statements) == 1


@pytest.mark.asyncio
async def test_postgres_records_reward_history_without_an_aging_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history: JsonDict = {"processed_reward_events": ["old"]}
    stored: dict[str, object] = {
        "id": str(uuid4()),
        "agent_id": "agent",
        "action_type": "tool_call",
        "node_role": "worker",
        "status": "active",
        **dict.fromkeys(("q_action", "q_hypothesis", "q_relevance", "q_composite"), 0.5),
        "scope_path": None,
        "metadata": history,
        **dict.fromkeys(("created_at", "updated_at"), "2026-12-01T00:00:00+00:00"),
    }
    store, scripted = _scripted_store(monkeypatch, [stored], [])

    recorded = await store.record_synapse(
        tenant_id=TENANT,
        agent_id="agent",
        action_type="tool_call",
        metadata={**history, "processed_aging_windows": ["forged"]},
    )

    assert recorded == stored
    written = scripted.parameters[0]["metadata"]
    assert isinstance(written, Jsonb)
    assert written.obj == history


@pytest.mark.asyncio
async def test_postgres_issues_no_write_when_no_command_applies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    synapse_id = str(uuid4())
    store, scripted = _scripted_store(monkeypatch, [], [synapse_id])

    receipts = await store.apply_synapse_q_updates(
        tenant_id=TENANT, updates=[SynapseQUpdateCommand(synapse_id=synapse_id, q_action=0.1)]
    )

    assert _dispositions(receipts) == [(synapse_id, "missing")]
    assert len(scripted.statements) == 1


@pytest.mark.asyncio
async def test_postgres_skips_an_empty_batch_and_breaks_rank_ties_by_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, scripted = _scripted_store(monkeypatch, [], [])

    assert await store.apply_synapse_q_updates(tenant_id=TENANT, updates=[]) == []
    assert scripted.statements == []
    assert await store.query_synapses(tenant_id=TENANT) == []
    assert "ORDER BY q_composite DESC, updated_at DESC, id ASC LIMIT" in scripted.statements[0]


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("metadata", "[]", "metadata must be a JSON object"),
        ("metadata", "not-json", "metadata must be a JSON object"),
        ("q_hypothesis", float("inf"), "finite Q-value"),
        ("updated_at", "2026-12-01T00:00:00", "offset timestamp"),
    ],
)
@pytest.mark.asyncio
async def test_sqlite_update_rejects_a_corrupt_row_unchanged(
    sqlite_store: SqliteBrainStore, column: str, value: str | float, message: str
) -> None:
    synapse_id = await _record(sqlite_store)
    with sqlite_store.get_sqlite_connection() as db:
        _ = db.execute("PRAGMA ignore_check_constraints = ON")
        _ = db.execute(f"UPDATE synapses SET {column} = ?", (value,))
    before = _sql(sqlite_store, "SELECT * FROM synapses")

    with pytest.raises(SynapseDataContractError, match=message):
        _ = await sqlite_store.update_synapse_q(
            tenant_id=TENANT, synapse_id=synapse_id, q_action=0.1
        )
    assert _sql(sqlite_store, "SELECT * FROM synapses") == before


@pytest.mark.parametrize("key", [None, "event"])
@pytest.mark.parametrize("value", [float("nan"), float("inf")])
@pytest.mark.asyncio
async def test_sqlite_refuses_a_non_finite_patch_instead_of_altering_it(
    sqlite_store: SqliteBrainStore, key: str | None, value: float
) -> None:
    synapse_id = await _record(sqlite_store)
    before = await _rows(sqlite_store)

    with pytest.raises(sqlite3.IntegrityError):
        _ = await sqlite_store.update_synapse_q(
            tenant_id=TENANT,
            synapse_id=synapse_id,
            metadata_patch={"n": value},
            idempotency_key=key,
        )
    assert await _rows(sqlite_store) == before
