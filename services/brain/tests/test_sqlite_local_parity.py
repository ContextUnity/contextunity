"""Local SQLite Brain parity: time filters, lexical/vector search, off-loop storage."""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from contextunity.core.sdk.conversation import (
    ConversationProjection,
    conversation_content_hash,
    conversation_retention_evidence_hash,
)
from contextunity.core.types import JsonDict
from contextunity.core.udb import (
    DebugCaseQuery,
    FaultOccurrence,
    MitigationAttempt,
    RecoveryEvidence,
    ReopenDebugCase,
    ResolveDebugCase,
    UdbComparisonKey,
)
from services.brain.tests._storage_parity_support import OTHER_TENANT, TENANT, _terminal_trace

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.protocols.cells import CellUpsertInput
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.admin_ops import AsyncSqliteAdminOps
from contextunity.brain.storage.sqlite.codecs import vec_to_bytes
from contextunity.brain.storage.sqlite.connection import SqliteConnectionMixin

_NOON = datetime(2026, 1, 10, 12, tzinfo=UTC)
_PLUS_TWO = timezone(timedelta(hours=2))
# Text exactly as the schema default ``datetime('now')`` / CURRENT_TIMESTAMP writes it.
_SQLITE_DEFAULT_FORMAT = "%Y-%m-%d %H:%M:%S"
_MICROSECOND = timedelta(microseconds=1)
# 300 microseconds apart within one millisecond; the earlier instant is written
# with +02:00, so its stored text sorts after the later UTC one.
_SUBMS_EARLIER = datetime(2026, 1, 10, 14, 0, 0, 100, tzinfo=_PLUS_TWO)
_SUBMS_LATER = datetime(2026, 1, 10, 12, 0, 0, 400, tzinfo=UTC)


async def _append_conversation(
    store: SqliteBrainStore,
    *,
    tenant_id: str,
    created_at: datetime,
    default_format: bool = False,
) -> UUID:
    """Append one record; ``default_format`` rewrites its time as schema-default text."""
    record_id = uuid4()
    content = f"note {record_id}"
    _ = await store.append_conversation_record(
        record_id=record_id,
        tenant_id=tenant_id,
        user_id="user-a",
        session_id="session-a",
        role="assistant",
        kind="conversation_note",
        content=content,
        content_hash=conversation_content_hash(content),
        source_hash="sha256:" + record_id.hex * 2,
        graph_run_id=None,
        metadata_version=1,
        idempotency_key=str(record_id),
        metadata={},
        created_at=None if default_format else created_at,
    )
    if default_format:
        with store.get_sqlite_connection() as db:
            _ = db.execute(
                "UPDATE conversation_records SET created_at = ? WHERE record_id = ?",
                (created_at.astimezone(UTC).strftime(_SQLITE_DEFAULT_FORMAT), str(record_id)),
            )
            db.commit()
    return record_id


@pytest.mark.asyncio
async def test_conversation_retention_compares_instants_across_stored_formats(
    sqlite_store: SqliteBrainStore,
) -> None:
    cases: tuple[tuple[str, datetime, bool, datetime, int], ...] = (
        # (case, row instant, stored as schema-default text, cutoff, expected deletions)
        ("default-row-newer-than-iso-cutoff", _NOON, True, _NOON - timedelta(hours=1), 0),
        ("default-row-older-than-iso-cutoff", _NOON, True, _NOON + timedelta(hours=1), 1),
        (
            "iso-row-newer-than-offset-cutoff",
            _NOON,
            False,
            datetime(2026, 1, 10, 13, 30, tzinfo=_PLUS_TWO),
            0,
        ),
        (
            "offset-row-older-than-utc-cutoff",
            _NOON.astimezone(_PLUS_TWO),
            False,
            _NOON + timedelta(hours=1),
            1,
        ),
        ("iso-row-equal-to-cutoff-is-kept", _NOON, False, _NOON, 0),
        ("sub-ms-older-offset-row-is-deleted", _SUBMS_EARLIER, False, _SUBMS_LATER, 1),
        ("sub-ms-newer-row-is-kept", _SUBMS_LATER, False, _SUBMS_EARLIER, 0),
        ("default-row-older-by-microseconds", _NOON, True, _NOON + _MICROSECOND, 1),
    )
    for case, row_instant, default_format, cutoff, expected in cases:
        record_id = await _append_conversation(
            sqlite_store, tenant_id=case, created_at=row_instant, default_format=default_format
        )

        receipt = await sqlite_store.apply_conversation_retention(
            tenant_id=case,
            record_ids=[record_id],
            cutoff=cutoff,
            policy_version="contextunity.conversation-retention/v1",
            hold_evidence_hash=conversation_retention_evidence_hash(
                tenant_id=case, cutoff=cutoff, record_ids=[record_id]
            ),
        )

        stats = await sqlite_store.get_conversation_history_stats(tenant_id=case)
        assert (case, receipt.deleted_count, stats.total) == (case, expected, 1 - expected)


@pytest.mark.asyncio
async def test_conversation_projections_order_and_age_mixed_format_rows(
    sqlite_store: SqliteBrainStore,
) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    aged_iso = await _append_conversation(
        sqlite_store, tenant_id=TENANT, created_at=now - timedelta(days=30, minutes=1)
    )
    young_default = await _append_conversation(
        sqlite_store,
        tenant_id=TENANT,
        created_at=now - timedelta(days=29, hours=23),
        default_format=True,
    )
    earlier_iso = await _append_conversation(
        sqlite_store, tenant_id=TENANT, created_at=now - timedelta(hours=3)
    )
    later_default = await _append_conversation(
        sqlite_store, tenant_id=TENANT, created_at=now - timedelta(hours=2), default_format=True
    )

    async def _ids(projection: ConversationProjection, older_than_days: int | None) -> list[UUID]:
        records = await sqlite_store.query_conversation_history(
            tenant_id=TENANT,
            projection=projection,
            user_id="user-a",
            session_id=None,
            graph_run_id=None,
            older_than_days=older_than_days,
            limit=10,
            offset=0,
        )
        return [record.record_id for record in records]

    stats = await sqlite_store.get_conversation_history_stats(tenant_id=TENANT)

    assert await _ids("older_than", 30) == [aged_iso]
    assert await _ids("recent", None) == [later_default, earlier_iso, young_default, aged_iso]
    assert stats.oldest == now - timedelta(days=30, minutes=1)
    assert stats.newest is not None
    assert stats.newest.replace(tzinfo=UTC) == now - timedelta(hours=2)


@pytest.mark.asyncio
async def test_conversation_pages_order_sub_millisecond_instants_across_offsets(
    sqlite_store: SqliteBrainStore,
) -> None:
    newest_first = [
        await _append_conversation(sqlite_store, tenant_id=TENANT, created_at=_SUBMS_LATER),
        await _append_conversation(sqlite_store, tenant_id=TENANT, created_at=_SUBMS_EARLIER),
        await _append_conversation(
            sqlite_store, tenant_id=TENANT, created_at=_NOON, default_format=True
        ),
    ]
    for limit, offset in ((1, 0), (1, 1), (1, 2), (2, 1), (3, 0)):
        records = await sqlite_store.query_conversation_history(
            tenant_id=TENANT,
            projection="recent",
            user_id="user-a",
            session_id=None,
            graph_run_id=None,
            older_than_days=None,
            limit=limit,
            offset=offset,
        )
        assert (limit, offset, [record.record_id for record in records]) == (
            limit,
            offset,
            newest_first[offset : offset + limit],
        )
    stats = await sqlite_store.get_conversation_history_stats(tenant_id=TENANT)

    assert stats.newest == _SUBMS_LATER
    assert stats.oldest is not None
    assert stats.oldest.replace(tzinfo=UTC) == _NOON


@pytest.mark.asyncio
async def test_trace_time_filters_compare_instants_across_formats(
    sqlite_store: SqliteBrainStore,
) -> None:
    trace = _terminal_trace(tenant_id=TENANT)
    aged_iso = _terminal_trace(tenant_id=OTHER_TENANT)
    for terminal in (trace, aged_iso):
        _ = await sqlite_store.finalize_execution_trace(terminal_trace=terminal)
    now = datetime.now(UTC).replace(microsecond=0)
    with sqlite_store.get_sqlite_connection() as db:
        _ = db.execute(
            "UPDATE execution_traces SET created_at = ? WHERE id = ?",
            (_NOON.strftime(_SQLITE_DEFAULT_FORMAT), trace["trace_id"]),
        )
        db.commit()
    since_cases: tuple[tuple[str, bool], ...] = (
        ("2026-01-10T11:00:00+00:00", True),
        ("2026-01-10T11:00:00Z", True),
        ("2026-01-10T13:30:00+02:00", True),
        ("2026-01-10 11:00:00", True),
        ("2026-01-10T12:00:00+00:00", False),
        ("2026-01-10T13:00:00+00:00", False),
        ("2026-01-10T15:00:00+02:00", False),
    )
    for since, expected in since_cases:
        rows = await sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a", since=since)
        assert (since, [row["id"] for row in rows]) == (
            since,
            [trace["trace_id"]] if expected else [],
        )
    with pytest.raises(BrainValidationError, match="since timestamp is invalid"):
        _ = await sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a", since="yesterday")

    # A legacy ISO-format row is aged by instant for the admin window and retention.
    admin = AsyncSqliteAdminOps(sqlite_store)
    age_cases: tuple[tuple[timedelta, int, int], ...] = (
        # (row age, traces inside the 1-hour admin window, rows deleted at 30 days)
        (timedelta(minutes=30), 1, 0),
        (timedelta(hours=2), 0, 0),
        (timedelta(days=30, minutes=1), 0, 1),
    )
    for age, expected_in_window, expected_deleted in age_cases:
        with sqlite_store.get_sqlite_connection() as db:
            _ = db.execute(
                "UPDATE execution_traces SET created_at = ? WHERE id = ?",
                ((now - age).isoformat(), aged_iso["trace_id"]),
            )
            db.commit()
        _, in_window = await admin.search_traces(
            tenant_id=OTHER_TENANT, agent_id=None, hours=1, limit=10, offset=0
        )
        deleted = await sqlite_store.delete_old_execution_traces(
            tenant_id=OTHER_TENANT, older_than_days=30
        )
        assert (age, in_window, deleted) == (age, expected_in_window, expected_deleted)

    # A stored value that is not a timestamp fails the statement instead of
    # being compared or ordered as an unknown instant.
    with sqlite_store.get_sqlite_connection() as db:
        _ = db.execute(
            "UPDATE execution_traces SET created_at = 'not-a-time' WHERE id = ?",
            (trace["trace_id"],),
        )
        db.commit()
    with pytest.raises(sqlite3.OperationalError, match="user-defined function"):
        _ = await sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a")


@pytest.mark.asyncio
async def test_trace_listings_order_mixed_format_rows_by_instant(
    sqlite_store: SqliteBrainStore,
) -> None:
    # Stored text in each supported legacy shape, keyed by its true UTC rank (newest first).
    stored_texts = (
        "2026-01-10T15:30:00+02:00",  # 13:30Z
        _SUBMS_LATER.isoformat(),  # 12:00:00.000400Z
        _SUBMS_EARLIER.isoformat(),  # 12:00:00.000100Z, written with +02:00
        "2026-01-10 12:00:00",
        "2026-01-10T11:00:00+00:00",
        "2026-01-10 10:00:00",
    )
    newest_first: list[str] = []
    for stored_text in stored_texts:
        terminal = _terminal_trace(tenant_id=TENANT)
        _ = await sqlite_store.finalize_execution_trace(terminal_trace=terminal)
        newest_first.append(str(terminal["trace_id"]))
        with sqlite_store.get_sqlite_connection() as db:
            _ = db.execute(
                "UPDATE execution_traces SET created_at = ? WHERE id = ?",
                (stored_text, terminal["trace_id"]),
            )
            db.commit()
    admin = AsyncSqliteAdminOps(sqlite_store)

    async def _user_page(limit: int, offset: int) -> list[JsonDict]:
        _ = offset
        return await sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a", limit=limit)

    async def _admin_page(limit: int, offset: int) -> list[JsonDict]:
        rows, total = await admin.search_traces(
            tenant_id=TENANT, agent_id=None, hours=None, limit=limit, offset=offset
        )
        assert total == len(stored_texts)
        return rows

    async def _session_page(limit: int, offset: int) -> list[JsonDict]:
        rows = await admin.get_session_traces(session_id="session-a", tenant_id=TENANT)
        return rows[offset : offset + limit]

    cases: tuple[tuple[str, Callable[[int, int], Awaitable[list[JsonDict]]], int, int], ...] = (
        ("user-limit-1", _user_page, 1, 0),
        ("user-limit-2", _user_page, 2, 0),
        ("user-limit-3", _user_page, 3, 0),
        ("user-all", _user_page, 6, 0),
        ("admin-first-page", _admin_page, 2, 0),
        ("admin-second-page", _admin_page, 2, 2),
        ("admin-third-page", _admin_page, 2, 4),
        ("admin-single-row-page", _admin_page, 1, 2),
        ("admin-all", _admin_page, 6, 0),
        ("session-history", _session_page, 6, 0),
    )
    for case, page, limit, offset in cases:
        rows = await page(limit, offset)
        assert (case, [row["id"] for row in rows]) == (
            case,
            newest_first[offset : offset + limit],
        )

    since_cases: tuple[tuple[str, int], ...] = (
        # (strict lower bound, number of newest rows after it)
        (_SUBMS_LATER.isoformat(), 1),
        (_SUBMS_EARLIER.isoformat(), 2),
        ((_SUBMS_EARLIER - _MICROSECOND).isoformat(), 3),
        ("2026-01-10T12:00:00+00:00", 3),
        ("2026-01-10T13:59:59.999999+02:00", 4),
    )
    for since, expected_count in since_cases:
        rows = await sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a", since=since)
        assert (since, [row["id"] for row in rows]) == (since, newest_first[:expected_count])


@pytest.mark.asyncio
async def test_debug_case_histories_and_listing_order_by_instant_across_offsets(
    sqlite_store: SqliteBrainStore,
) -> None:
    earlier = FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=TENANT,
        producer_id="router:memory-read",
        idempotency_key="run-1:1",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id=TENANT,
            operation_kind="brain_search",
            subject_ref="cell:ab12",
            capability_class="brain:search",
        ),
        occurred_at=_SUBMS_EARLIER,
    )
    later = earlier.model_copy(
        update={
            "occurrence_id": uuid4(),
            "idempotency_key": "run-1:2",
            "occurred_at": _SUBMS_LATER,
        }
    )
    case = await sqlite_store.report_fault_occurrence(earlier)
    case = await sqlite_store.report_fault_occurrence(later)
    # Every later history pair repeats the shape: the earlier instant is written
    # with +02:00 and precedes the later UTC one by 300 microseconds.
    attempts: list[UUID] = []
    for index, attempted_at in enumerate((_SUBMS_EARLIER, _SUBMS_LATER)):
        attempt = MitigationAttempt(
            attempt_id=uuid4(),
            case_id=case.case_id,
            expected_case_revision=case.case_revision,
            kind="retry",
            idempotency_key=f"mitigation-{index}",
            attempted_at=attempted_at + timedelta(minutes=1),
        )
        case = await sqlite_store.report_mitigation_attempt(tenant_id=TENANT, attempt=attempt)
        attempts.append(attempt.attempt_id)
    recoveries: list[UUID] = []
    for index, verified_at in enumerate((_SUBMS_EARLIER, _SUBMS_LATER)):
        recovery = RecoveryEvidence(
            recovery_id=uuid4(),
            case_id=case.case_id,
            policy_version=case.policy_version,
            comparison_key=case.comparison_key,
            expected_case_revision=case.case_revision,
            exposure_id=f"retry-success-{index}",
            verified_at=verified_at + timedelta(minutes=2),
        )
        case = await sqlite_store.report_recovery_evidence(tenant_id=TENANT, evidence=recovery)
        recoveries.append(recovery.recovery_id)
    case = await sqlite_store.resolve_debug_case(
        tenant_id=TENANT,
        command=ResolveDebugCase(
            case_id=case.case_id,
            expected_case_revision=case.case_revision,
            resolution_id="resolution-1",
            resolved_at=_SUBMS_EARLIER + timedelta(minutes=3),
        ),
    )
    case = await sqlite_store.reopen_debug_case(
        tenant_id=TENANT,
        command=ReopenDebugCase(
            case_id=case.case_id,
            expected_case_revision=case.case_revision,
            reopen_id="reopen-1",
            trigger_occurrence_id=later.occurrence_id,
            reopened_at=_SUBMS_LATER + timedelta(minutes=3),
        ),
    )
    expected_history = (
        [earlier.occurrence_id, later.occurrence_id],
        attempts,
        recoveries,
        ["resolved", "reopened"],
    )

    for history_limit in (1, 2):
        detail = await sqlite_store.get_debug_case_detail(
            tenant_id=TENANT, case_id=case.case_id, history_limit=history_limit
        )
        assert detail is not None
        assert (
            [view.occurrence_id for view in detail.occurrences],
            [view.attempt_id for view in detail.mitigations],
            [view.recovery_id for view in detail.recoveries],
            [view.transition_kind for view in detail.transitions],
        ) == tuple(history[:history_limit] for history in expected_history)

    # Cases with equal fault counts list by last occurrence instant, newest first.
    single_fault_cases = [
        await sqlite_store.report_fault_occurrence(
            earlier.model_copy(
                update={
                    "occurrence_id": uuid4(),
                    "idempotency_key": f"run-2:{fingerprint}",
                    "fingerprint": fingerprint * 64,
                    "occurred_at": occurred_at,
                }
            )
        )
        for fingerprint, occurred_at in (("b", _SUBMS_LATER), ("c", _SUBMS_EARLIER))
    ]
    for limit in (2, 3):
        listed = await sqlite_store.query_debug_cases(
            tenant_id=TENANT, query=DebugCaseQuery(limit=limit)
        )
        assert (limit, [item.case_id for item in listed]) == (
            limit,
            [case.case_id, *(item.case_id for item in single_fault_cases)][:limit],
        )


@pytest.mark.asyncio
async def test_lexical_search_matches_literal_tokens_with_and_semantics(
    sqlite_store: SqliteBrainStore,
) -> None:
    contents = {
        "percent": "discount 100% guaranteed",
        "plain": "discount 1000 units guaranteed",
        "underscore": "use snake_case names",
        "spaced": "use snakeXcase names",
        "multi": "alpha beta gamma",
        "reversed": "gamma then alpha",
        "single": "alpha only",
        "backslash": "path C:\\temp here",
    }
    _ = await sqlite_store.upsert_cells(
        tenant_id=TENANT,
        cells=[
            CellUpsertInput(cell_kind="chunk", content=content, cell_id=cell_id)
            for cell_id, content in contents.items()
        ],
    )
    _ = await sqlite_store.upsert_cell(
        tenant_id=OTHER_TENANT,
        cell_id="foreign",
        cell_kind="chunk",
        content="alpha gamma 100% snake_case C:\\temp",
    )
    cases: tuple[tuple[str, set[str]], ...] = (
        ("100%", {"percent"}),
        ("%", {"percent"}),
        ("snake_case", {"underscore"}),
        ("_", {"underscore"}),
        ("C:\\temp", {"backslash"}),
        ("alpha gamma", {"multi", "reversed"}),
        ("  gamma\talpha  alpha ", {"multi", "reversed"}),
        ("ALPHA", {"multi", "reversed", "single"}),
        ("alpha missing", set()),
        ("guaranteed 100%", {"percent"}),
    )
    for query, expected in cases:
        searched = await sqlite_store.hybrid_search(
            query_text=query, query_vec=[], tenant_id=TENANT, limit=20
        )
        queried = await sqlite_store.query_cells(tenant_id=TENANT, query_text=query, limit=20)

        assert (query, {result.node.id for result in searched}) == (query, expected)
        assert (query, {str(row["id"]) for row in queried}) == (query, expected)


@pytest.mark.asyncio
async def test_vector_search_ranks_inside_the_tenant_when_foreign_vectors_dominate(
    sqlite_store: SqliteBrainStore,
) -> None:
    if not sqlite_store.has_sqlite_vec():
        pytest.skip("sqlite-vec unavailable")
    # More foreign vectors than one sqlite-vec KNN window (4096), all nearer to the query.
    foreign_ids = [f"foreign-{index}" for index in range(4097)]
    _ = await sqlite_store.upsert_cells(
        tenant_id=OTHER_TENANT,
        cells=[
            CellUpsertInput(cell_kind="chunk", content=cell_id, cell_id=cell_id)
            for cell_id in foreign_ids
        ],
    )
    with sqlite_store.get_sqlite_connection() as db:
        _ = db.executemany(
            "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
            [(cell_id, vec_to_bytes([0.0] * 8)) for cell_id in foreign_ids],
        )
        db.commit()
    for cell_id, distance, visibility in (
        ("near", 0.5, "tenant"),
        ("far", 0.9, "tenant"),
        ("private", 0.1, "private"),
    ):
        _ = await sqlite_store.upsert_cell(
            tenant_id=TENANT,
            cell_id=cell_id,
            cell_kind="chunk",
            content=cell_id,
            user_id="owner" if visibility == "private" else None,
            visibility="private" if visibility == "private" else "tenant",
        )
        _ = await sqlite_store.restore_cell_embedding(
            tenant_id=TENANT, cell_id=cell_id, vector=[distance] * 8
        )
    cases: tuple[tuple[str, str | None, int, list[str]], ...] = (
        # (tenant, user, candidate_k, expected ids nearest first)
        (TENANT, None, 1, ["near"]),
        (TENANT, None, 5, ["near", "far"]),
        (TENANT, "owner", 5, ["private", "near", "far"]),
        ("empty-tenant", None, 5, []),
    )
    for tenant_id, user_id, candidate_k, expected in cases:
        results = await sqlite_store.hybrid_search(
            query_text="",
            query_vec=[0.0] * 8,
            tenant_id=tenant_id,
            user_id=user_id,
            candidate_k=candidate_k,
            limit=5,
        )
        assert (tenant_id, user_id, [result.node.id for result in results]) == (
            tenant_id,
            user_id,
            expected,
        )


@pytest.mark.asyncio
async def test_storage_coroutines_run_on_one_worker_thread_and_keep_the_loop_free(
    sqlite_store: SqliteBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened_on: list[int] = []
    release = threading.Event()
    release.set()
    open_private = SqliteBrainStore._get_connection  # pyright: ignore[reportPrivateUsage]

    def _recording_private(
        self: SqliteBrainStore, *, load_vector: bool = True
    ) -> sqlite3.Connection:
        assert release.wait(timeout=2), "event loop stayed blocked behind the storage call"
        opened_on.append(threading.get_ident())
        return open_private(self, load_vector=load_vector)

    monkeypatch.setattr(SqliteBrainStore, "_get_connection", _recording_private)
    admin = AsyncSqliteAdminOps(sqlite_store)
    calls: tuple[Callable[[], Awaitable[object]], ...] = (
        lambda: sqlite_store.upsert_cell(tenant_id=TENANT, cell_kind="chunk", content="off loop"),
        lambda: sqlite_store.hybrid_search(query_text="off", query_vec=[], tenant_id=TENANT),
        lambda: sqlite_store.query_cells(tenant_id=TENANT),
        lambda: sqlite_store.get_traces(tenant_id=TENANT, user_id="user-a"),
        lambda: sqlite_store.get_conversation_history_stats(tenant_id=TENANT),
        lambda: sqlite_store.prune_expired_blackboard(tenant_id=TENANT),
        lambda: admin.list_tenants(),
        lambda: admin.get_cells(tenant_id=TENANT, kind=None, limit=5),
    )
    for call in calls:
        _ = await call()

    assert len(opened_on) >= len(calls)
    assert len(set(opened_on)) == 1
    assert threading.get_ident() not in opened_on

    # The loop keeps running while a storage call is in flight: only the loop
    # releases the worker, so a call executed on the loop could never finish.
    release.clear()
    in_flight = asyncio.ensure_future(sqlite_store.query_cells(tenant_id=TENANT))
    await asyncio.sleep(0)
    assert not in_flight.done()
    release.set()
    assert len(await asyncio.wait_for(in_flight, timeout=5)) == 1


def test_every_storage_coroutine_method_is_routed_off_loop() -> None:
    unrouted = [
        f"{owner.__name__}.{name}"
        for owner in (SqliteBrainStore, AsyncSqliteAdminOps)
        for name, member in inspect.getmembers(owner, inspect.iscoroutinefunction)
        if not getattr(member, "__sqlite_off_loop__", False)
    ]

    assert unrouted == []
    assert len(inspect.getmembers(SqliteBrainStore, inspect.iscoroutinefunction)) > 100


_PROBE_CONTEXT: contextvars.ContextVar[str] = contextvars.ContextVar("probe", default="unset")


class _WorkerProbe(SqliteConnectionMixin):
    async def context_value(self) -> tuple[str, int]:
        return _PROBE_CONTEXT.get(), threading.get_ident()

    async def nested(self) -> tuple[tuple[str, int], int]:
        return await self.context_value(), threading.get_ident()

    async def failing(self) -> None:
        raise ValueError("storage failure")

    async def awaits_the_loop(self) -> None:
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_worker_seam_propagates_context_nested_calls_and_failures() -> None:
    probe = _WorkerProbe()
    token = _PROBE_CONTEXT.set("tenant-context")
    try:
        (inner_context, inner_thread), outer_thread = await probe.nested()
    finally:
        _PROBE_CONTEXT.reset(token)

    assert inner_context == "tenant-context"
    assert inner_thread == outer_thread != threading.get_ident()
    with pytest.raises(ValueError, match="storage failure"):
        await probe.failing()
    with pytest.raises(RuntimeError, match="awaited non-storage work"):
        await probe.awaits_the_loop()
    assert (await probe.context_value())[1] == outer_thread


@pytest.mark.asyncio
async def test_connections_refuse_extension_loading_after_sqlite_vec_is_loaded(
    sqlite_store: SqliteBrainStore,
) -> None:
    async with await sqlite_store.tenant_connection(TENANT) as tenant_db:
        with sqlite_store.get_sqlite_connection() as admin_db:
            for db in (admin_db, tenant_db):
                with pytest.raises(sqlite3.OperationalError, match="not authorized"):
                    db.load_extension("unavailable-extension")
                with pytest.raises(sqlite3.OperationalError, match="not authorized"):
                    _ = db.execute("SELECT load_extension('unavailable-extension')")
                if sqlite_store.has_sqlite_vec():
                    assert db.execute("SELECT vec_version()").fetchone() is not None


@pytest.mark.asyncio
async def test_cu_utc_normalizes_every_stored_shape_on_storage_connections(
    sqlite_store: SqliteBrainStore,
) -> None:
    cases: tuple[tuple[str | None, str | None], ...] = (
        ("2026-01-10 12:00:00", "2026-01-10T12:00:00.000000"),
        ("2026-01-10T12:00:00", "2026-01-10T12:00:00.000000"),
        ("2026-01-10T12:00:00Z", "2026-01-10T12:00:00.000000"),
        ("2026-01-10T12:00:00.5+00:00", "2026-01-10T12:00:00.500000"),
        ("2026-01-10T14:00:00.000100+02:00", "2026-01-10T12:00:00.000100"),
        ("2026-01-10T00:30:00-05:30", "2026-01-10T06:00:00.000000"),
        ("2026-01-01T01:00:00+02:00", "2025-12-31T23:00:00.000000"),
        (None, None),
    )
    async with await sqlite_store.tenant_connection(TENANT) as tenant_db:
        with sqlite_store.get_sqlite_connection() as admin_db:
            for db in (admin_db, tenant_db):
                for stored, expected in cases:
                    row = db.execute("SELECT cu_utc(?)", (stored,)).fetchone()
                    assert (stored, row[0]) == (stored, expected)
                for invalid in ("", "not-a-time", "2026-13-40", 1768046400):
                    with pytest.raises(sqlite3.OperationalError, match="user-defined function"):
                        _ = db.execute("SELECT cu_utc(?)", (invalid,))
