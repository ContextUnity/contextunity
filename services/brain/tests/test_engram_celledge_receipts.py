"""Subject-bound CellEdge receipt acceptance across the SQLite and PostgreSQL adapters."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping, Sequence, Sized
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import TypedDict
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import CellEdgeRevisionRef, CellRelation, UuidCellEdgeEvidenceRef
from contextunity.core.engram_audience import ProjectEngramAudience
from contextunity.core.engram_operations import RecordEngramOperationAttemptRequest
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsMatch,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.engram_sources import SelectEngramSourcesReceipt
from contextunity.core.engram_view import (
    EngramViewEvidenceCellEdge,
    EngramViewEvidenceSection,
    EngramViewIndex,
    EngramViewRequest,
    EngramViewSection,
)
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramRecord,
    ProposeEngramInput,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.project_binding import ProjectBound
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import is_object_dict, is_object_list
from psycopg.types.json import Jsonb
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import (
    EdgeFixture,
    SourceCellFixture,
    advance_edge,
    advance_source_cell,
    create_edge,
    delete_source_cell,
    source_cell,
)
from services.brain.tests.engram_source_purge_support import purge

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams import edge_evidence_receipts
from contextunity.brain.engrams.curator import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.dependency_index import EngramEdgeDependencyReceipt
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.view import EngramViewPolicySettings, generate_engram_view
from contextunity.brain.storage import engram_view_batch_sql
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _RowKeys(TypedDict):
    tenant_id: str
    user_id: str
    project_id: str


_KEYS = _RowKeys(tenant_id="tenant-a", user_id="user-a", project_id="project-a")
_SCOPE = SearchScope(mode="exact", path="project.engram")
_VIEW_SETTINGS = EngramViewPolicySettings(
    enabled=True, max_index_bytes=65_536, max_sections=16, max_fidelity_delta=0
)
_JSON_COLUMNS = frozenset(
    "receipt_json reference_json provenance evidence_refs review lines_json references_json "
    "prompt_cache_metadata_json batch_linked_cell_ids batch_evidence_refs batch_edge_receipts "
    "batch_edge_evidence batch_edge_cells".split()
)
_PG_TO_SQLITE = (
    (r"SELECT pg_advisory.*", "SELECT 1"),
    (r"::\w+(\[\])?", ""),
    (r"to_jsonb\(ARRAY\(SELECT", "(SELECT json_group_array(item) FROM (SELECT"),
    (r"jsonb_build_object\(", "json_object("),
    (r"\sFOR (UPDATE|SHARE)( OF [\w, ]+)?", ""),
    (r"= ANY\(%\((\w+)\)s\)", r"IN (SELECT value FROM json_each(:\1))"),
    (r"jsonb_agg\((\w+\.\w+_json) ", r"json_group_array(json(\1) "),
    (r"jsonb_agg\(", "json_group_array("),
    (r"now\(\)", "datetime('now')"),
    (r"%\((\w+)\)s", r":\1"),
    (r"%s", "?"),
)


class _TracingSqliteBrainStore(SqliteBrainStore):
    """Record every statement that reaches the shared SQLite rows."""

    def __init__(self, path: str) -> None:
        self.statements: list[str] = []
        super().__init__(path)

    def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection:
        db = super()._get_connection(load_vector=load_vector)
        db.set_trace_callback(self.statements.append)
        return db


@dataclass(frozen=True)
class _PostgresLog:
    """The transaction modes and untranslated statements one PostgreSQL adapter issued."""

    snapshots: list[bool] = field(default_factory=list)
    statements: list[str] = field(default_factory=list)


class _FakePgConnection:
    """Run the PostgreSQL adapter's own statements over the shared SQLite rows.

    Dialect, RLS, and locking stay with the live PostgreSQL lane.
    """

    def __init__(self, db: sqlite3.Connection, statements: list[str]) -> None:
        self._db = db
        self._statements = statements
        self._result = db.cursor()

    def cursor(self, **_: object) -> _FakePgConnection:
        return _FakePgConnection(self._db, self._statements)

    async def execute(
        self, query: str | bytes, params: Mapping[str, object] | Sequence[object] = ()
    ) -> _FakePgConnection:
        sql = query.decode() if isinstance(query, bytes) else query
        self._statements.append(sql)
        for pattern, replacement in _PG_TO_SQLITE:
            sql = re.sub(pattern, replacement, sql, flags=re.DOTALL)
        self._result = self._db.execute(
            sql,
            {key: _sqlite_value(value) for key, value in params.items()}
            if isinstance(params, Mapping)
            else tuple(map(_sqlite_value, params)),
        )
        return self

    @property
    def rowcount(self) -> int:
        return self._result.rowcount

    async def fetchall(self) -> list[dict[str, object]]:
        return [
            {
                key: json.loads(row[key]) if key in _JSON_COLUMNS and row[key] else row[key]
                for key in row.keys()
            }
            for row in self._result.fetchall()
        ]


def _sqlite_value(value: object) -> object:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Jsonb):
        return json.dumps(value.obj, separators=(",", ":"))
    return json.dumps(value) if isinstance(value, list) else value


@dataclass(frozen=True)
class _Backend:
    """One adapter under test and the SQLite rows it shares with the seeding store."""

    rows: _TracingSqliteBrainStore
    store: SqliteBrainStore | PostgresBrainStore
    log: _PostgresLog = field(default_factory=_PostgresLog)

    @property
    def curator(self) -> EngramCurator:
        return EngramCurator(
            storage=self.store,
            settings=EngramPolicySettings(enabled=True, policy_version="receipt-test/v1"),
            view_settings=_VIEW_SETTINGS,
        )

    def execute(self, sql: str, *params: object) -> list[tuple[object, ...]]:
        with self.rows.get_sqlite_connection() as db:
            return [tuple(row) for row in db.execute(sql, params).fetchall()]

    def counts(self) -> list[tuple[object, ...]]:
        return self.execute(
            "SELECT (SELECT COUNT(*) FROM engrams), (SELECT COUNT(*) FROM engram_operations), "
            "(SELECT COUNT(*) FROM engram_dependencies), "
            "(SELECT COUNT(*) FROM engram_edge_subject_receipts), "
            "(SELECT COUNT(*) FROM engram_view_indexes)"
        )

    async def matches(
        self, subject: EngramVerifiedSubject, record: EngramRecord
    ) -> tuple[ResolveEngramsByEvidenceRefsMatch, ...]:
        references = (ref for ref in record.evidence_refs if isinstance(ref, CellEdgeRevisionRef))
        resolved = await self.rows.resolve_engrams_by_evidence_refs(
            subject=subject,
            **_KEYS,
            request=ResolveEngramsByEvidenceRefsRequest(
                evidence_refs=(next(references),), scope=_SCOPE
            ),
        )
        return resolved.matches

    def stored_view(
        self, subject: EngramVerifiedSubject, record: EngramRecord
    ) -> Coroutine[object, object, EngramViewIndex | None]:
        """Read the persisted View directly from its storage owner."""
        return self.store.get_engram_view(
            subject=subject,
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )

    async def read_views(
        self, subject: EngramVerifiedSubject, record: EngramRecord
    ) -> tuple[EngramViewIndex | None, EngramViewIndex | None]:
        """Read the same parent through the single-View and batch View paths."""
        view = await self.curator.get_engram_view(
            subject=subject, **_KEYS, request=_view_request(record)
        )
        (item,) = await self.store.get_engram_view_batch(
            subject=subject, **_KEYS, scope=_SCOPE, matches=await self.matches(subject, record)
        )
        assert item.record == record
        return view, item.view


@pytest.fixture(params=("sqlite", "postgres"))
def backend(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> _Backend:
    rows = _TracingSqliteBrainStore(str(tmp_path / "receipts.sqlite3"))
    if request.param == "sqlite":
        return _Backend(rows, rows)
    store = PostgresBrainStore(dsn="postgresql://unused")
    log = _PostgresLog()

    @asynccontextmanager
    async def connection() -> AsyncGenerator[_FakePgConnection]:
        with rows.get_sqlite_connection() as db:
            yield _FakePgConnection(db, log.statements)

    async def tenant_connection(
        _tenant_id: str, _user_id: str | None = None, *, repeatable_read: bool = False
    ) -> object:
        log.snapshots.append(repeatable_read)
        return connection()

    monkeypatch.setattr(store, "tenant_connection", tenant_connection)
    return _Backend(rows, store, log)


async def _cell(rows: SqliteBrainStore) -> UUID:
    cell = await source_cell(rows, scope_path=_SCOPE.path, user_id=None, visibility="tenant")
    return cell.cell_id


async def _command(
    rows: SqliteBrainStore, *, supporting: UUID | None = None, edge_count: int = 2
) -> EngramCommand:
    """Seed current reviewed CellEdges and cite them against their identity order."""
    cells = [await _cell(rows) for _ in range(edge_count + 1)]
    review_ref = UuidCellEdgeEvidenceRef(kind="brain_cell", id=supporting or await _cell(rows))
    edges = [
        await create_edge(
            rows,
            tenant_id="tenant-a",
            source_cell_id=cells[0],
            target_cell_id=target,
            review_ref=review_ref,
        )
        for target in cells[1:]
    ]
    references = tuple(
        edge.evidence_ref()
        for edge in sorted(edges, key=lambda edge: str(edge.edge_id), reverse=True)
    )
    return EngramCommand(
        operation_id=uuid4(),
        markdown=f"# CellEdge receipts {cells[0]}",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cells[0],),
        evidence_refs=references or (EngramEvidenceUuidRef(kind="brain_cell", id=cells[0]),),
        submitted_confidence=0.5,
    )


async def _single_edge_command(
    rows: SqliteBrainStore,
) -> tuple[EngramCommand, EdgeFixture, SourceCellFixture]:
    """Cite one current CellEdge, returning it with the source of its target Cell."""
    target = await source_cell(rows, scope_path=_SCOPE.path, user_id=None, visibility="tenant")
    source = await _cell(rows)
    edge = await create_edge(
        rows, tenant_id="tenant-a", source_cell_id=source, target_cell_id=target.cell_id
    )
    command = EngramCommand(
        operation_id=uuid4(),
        markdown=f"# One CellEdge {source}",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(source,),
        evidence_refs=(edge.evidence_ref(),),
        submitted_confidence=0.5,
    )
    return command, edge, target


def _trace(backend: _Backend) -> tuple[EngramEvidenceUuidRef, UUID]:
    """Seed one terminal execution the verified subject owns, with its graph run."""
    trace_id, run_id = uuid4(), uuid4()
    backend.execute(
        "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, "
        "terminal_status, payload_digest, metadata) "
        "VALUES (?, 'tenant-a', 'agent', 'user-a', ?, 'succeeded', ?, ?)",
        str(trace_id),
        str(run_id),
        "a" * 64,
        json.dumps({"project_id": "project-a", "source_scope_path": "project.engram"}),
    )
    return EngramEvidenceUuidRef(kind="execution_trace", id=trace_id), run_id


async def _synapse(backend: _Backend) -> EngramEvidenceUuidRef:
    """Record one current Synapse whose terminal execution the verified subject owns."""
    _, run_id = _trace(backend)
    synapse = await backend.rows.record_synapse(
        tenant_id="tenant-a",
        agent_id="agent",
        action_type="node_execution",
        graph_run_id=str(run_id),
    )
    return EngramEvidenceUuidRef(kind="brain_synapse", id=UUID(str(synapse["id"])))


def _proposal(command: EngramCommand) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# Proposed CellEdge receipts",
        kind=command.kind,
        linked_cell_ids=command.linked_cell_ids,
        evidence_refs=command.evidence_refs,
        submitted_confidence=0.5,
    )


async def _service_commit(
    backend: _Backend, command: EngramCommand
) -> tuple[EngramVerifiedSubject, EngramOwner, EngramOperationCommit]:
    """Record the operation attempt that admits one service-owned curation."""
    now = datetime.now(timezone.utc)
    audience = ProjectEngramAudience(kind="project", tenant_id="tenant-a", project_id="project-a")
    owner = EngramOwner.from_audience(audience, producer_project_id="project-a")
    subject = EngramVerifiedSubject("tenant-a", None, ProjectBound("project-a"))
    commit = EngramOperationCommit(
        operation_id=command.operation_id,
        input_digest_version=2,
        input_digest="a" * 64,
        selection=SelectEngramSourcesReceipt(
            audience=audience,
            accepted_at_start=now - timedelta(days=1),
            accepted_at_end=now + timedelta(days=1),
        ),
    )
    await backend.rows.record_engram_operation_attempt(
        owner=owner,
        request=RecordEngramOperationAttemptRequest(
            operation_id=command.operation_id,
            audience=audience,
            input_digest_version=2,
            input_digest=commit.input_digest,
            selection=commit.selection,
            previous_engram_id=None,
            expected_revision=None,
            initiator_user_id=None,
        ),
    )
    return subject, owner, commit


def _view_request(record: EngramRecord) -> EngramViewRequest:
    return EngramViewRequest(
        engram_id=record.engram_id,
        scope=_SCOPE,
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )


def _edge_rows(record: EngramRecord) -> tuple[EngramViewEvidenceCellEdge, ...]:
    return tuple(
        EngramViewEvidenceCellEdge(
            edge_id=reference.edge_id,
            revision_id=reference.revision_id,
            content_hash=reference.content_hash,
            relation=CellRelation.SUPPORTS,
        )
        for reference in record.evidence_refs
        if isinstance(reference, CellEdgeRevisionRef)
    )


def _served_edge_rows(view: EngramViewIndex | None) -> tuple[EngramViewEvidenceCellEdge, ...]:
    assert view is not None
    return tuple(
        row
        for section in view.decoded_sections()
        for row in section.rows
        if isinstance(row, EngramViewEvidenceCellEdge)
    )


@pytest.mark.asyncio
async def test_user_curation_and_views_carry_exact_subject_receipts(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    command = await _command(backend.rows)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )

    assert await backend.store.materialize_engram_view_edge_rows(
        subject=engram_subject, tenant_id="tenant-a", record=record
    ) == _edge_rows(record)
    for view in await backend.read_views(engram_subject, record):
        assert _served_edge_rows(view) == _edge_rows(record)
    assert (
        await backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command)
        == record
    )


_WELL_FORMED_TAMPERS = {
    "endpoint_pin": f"json_set(receipt_json, '$.pins[0].cell_content_hash', 'sha256:{'f' * 64}')",
    "supporting_pin": f"json_set(receipt_json, '$.pins[2].source_revision_id', '{UUID(int=1)}')",
    "wrong_relation": "json_set(receipt_json, '$.relation', 'OPPOSES')",
}
_TAMPERS = {
    "malformed": "'{}'",
    "missing_relation": "json_remove(receipt_json, '$.relation')",
    "edge_revision": f"json_set(receipt_json, '$.edge_revision_id', '{UUID(int=1)}')",
    "edge_hash": f"json_set(receipt_json, '$.edge_content_hash', '{'f' * 64}')",
    "tenant": "replace(receipt_json, '\"tenant-a\"', '\"tenant-b\"')",
    "owner": "replace(receipt_json, '\"user-a\"', '\"user-b\"')",
    "project": "replace(receipt_json, '\"project-a\"', '\"project-b\"')",
    "scope": "replace(receipt_json, 'project.engram', 'project.other')",
    "visibility": "replace(receipt_json, 'visibility\":\"tenant', 'visibility\":\"private')",
    **_WELL_FORMED_TAMPERS,
}


_ROW_TAMPERS = {
    "deleted": "DELETE FROM engram_edge_subject_receipts",
    "edge_id_key": "UPDATE engram_edge_subject_receipts AS stored "
    "SET edge_id = 'ffffffff-ffff-4fff-8fff-ffffffffffff' WHERE edge_id = ("
    "SELECT MAX(edge_id) FROM engram_edge_subject_receipts WHERE engram_id = stored.engram_id)",
    "revision_key": "UPDATE engram_edge_subject_receipts SET revision = revision + 1",
    "tenant_key": "UPDATE engram_edge_subject_receipts SET tenant_id = 'tenant-b'",
}
# A draft left without one receipt reads like a draft stored before proposals wrote receipts.
_RECEIPTLESS_TAMPERS = ("deleted", "revision_key", "tenant_key")


def _tamper(backend: _Backend, tamper: str) -> None:
    """Alter persisted receipts, or only a stored key, and prove the rows really changed."""
    select = "SELECT tenant_id, revision, edge_id, receipt_json FROM engram_edge_subject_receipts"
    before = backend.execute(select)
    # A plain connection leaves foreign keys off, so key corruption reaches the read guards.
    db = sqlite3.connect(backend.rows.db_path)
    try:
        db.execute(
            _ROW_TAMPERS.get(tamper)
            or f"UPDATE engram_edge_subject_receipts SET receipt_json = {_TAMPERS[tamper]}"
        )
        db.commit()
    finally:
        db.close()
    assert before and backend.execute(select) != before


@pytest.mark.asyncio
@pytest.mark.parametrize("tamper", (*_TAMPERS, *_ROW_TAMPERS))
async def test_tampered_receipts_deny_replay_and_views_without_mutation(
    backend: _Backend, engram_subject: EngramVerifiedSubject, tamper: str
) -> None:
    command = await _command(backend.rows)
    proposal = _proposal(command)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    draft = await backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal)
    assert (
        await backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal)
        == draft
    )
    _tamper(backend, tamper)
    counts = backend.counts()

    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command)
    replay = partial(
        backend.store.propose_engram, subject=engram_subject, **_KEYS, proposal=proposal
    )
    if tamper in _RECEIPTLESS_TAMPERS:
        assert await replay() == draft
    else:
        with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
            await replay()
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await backend.store.materialize_engram_view_edge_rows(
            subject=engram_subject, tenant_id="tenant-a", record=record
        )
    assert await backend.read_views(engram_subject, record) == (None, None)
    assert backend.counts() == counts


@pytest.mark.asyncio
async def test_overflowing_receipts_are_rejected_from_a_bounded_read(
    backend: _Backend, engram_subject: EngramVerifiedSubject, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = await _command(backend.rows)
    proposal = _proposal(command)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    await backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal)
    backend.execute(
        """WITH RECURSIVE extra(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM extra WHERE n < 300)
           INSERT INTO engram_edge_subject_receipts
           SELECT engram_id, revision, tenant_id, printf('ffffffff-ffff-4fff-8fff-%012d', n),
                  receipt_json
           FROM extra, (SELECT * FROM engram_edge_subject_receipts GROUP BY engram_id)"""
    )
    transferred: list[int] = []
    decode_items = edge_evidence_receipts.json_object_items

    def record_transfer(payloads: object, *, bound: int | None = None) -> object:
        items: object = json.loads(payloads) if isinstance(payloads, str) else payloads
        if isinstance(items, Sized):
            transferred.append(len(items))
        return decode_items(payloads, bound=bound)

    monkeypatch.setattr(edge_evidence_receipts, "json_object_items", record_transfer)

    for transition in (
        lambda: backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command),
        lambda: backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal),
        lambda: backend.store.materialize_engram_view_edge_rows(
            subject=engram_subject, tenant_id="tenant-a", record=record
        ),
    ):
        with pytest.raises(BrainValidationError, match="bound is exceeded"):
            await transition()
    assert transferred == [129, 129, 129]
    assert await backend.read_views(engram_subject, record) == (None, None)
    assert transferred.count(129) == 5 and max(transferred) == 129


@pytest.mark.asyncio
async def test_overflowing_edge_evidence_denies_the_batch_view_from_a_bounded_read(
    backend: _Backend, engram_subject: EngramVerifiedSubject, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=await _command(backend.rows)
    )
    matches = await backend.matches(engram_subject, record)
    cited = str(_edge_rows(record)[0].edge_id)
    extra = (
        "WITH RECURSIVE extra(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM extra WHERE n < 300), "
        "copy(id) AS (SELECT printf('ffffffff-ffff-4fff-8fff-%012d', n) FROM extra) "
    )
    backend.execute(
        f"""{extra} INSERT INTO cell_edge_revisions
            SELECT tenant_id, copy.id, revision_id, revision_number, source_cell_id,
                   target_cell_id, relation, weight, evidence_refs, review, origin, content_hash,
                   created_at
            FROM copy, cell_edge_revisions WHERE edge_id = ?""",
        cited,
    )
    backend.execute(
        f"""{extra} INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id,
                                            relation, current_revision_id)
            SELECT tenant_id, copy.id, source_cell_id, target_cell_id, copy.id,
                   current_revision_id
            FROM copy, cell_edges WHERE edge_id = ?""",
        cited,
    )
    backend.execute(
        f"""{extra} INSERT INTO engram_dependencies
            SELECT engram_id, revision, tenant_id, project_id, dependency_kind, copy.id,
                   source_id, source_revision_id, source_content_hash, source_manifest_hash,
                   edge_revision_id, content_hash, source_cell_id, target_cell_id
            FROM copy, engram_dependencies WHERE dependency_id = ?""",
        cited,
    )
    transferred: list[int] = []
    admitted: list[object] = []
    decode_items = engram_view_batch_sql.json_object_items
    admit_view: Callable[..., object] = getattr(engram_view_batch_sql, "admitted_batch_view")

    def record_transfer(payloads: object, *, bound: int | None = None) -> object:
        items: object = json.loads(payloads) if isinstance(payloads, str) else payloads
        if bound is not None and isinstance(items, Sized):
            transferred.append(len(items))
        return decode_items(payloads, bound=bound)

    def record_admission(*args: object, **kwargs: object) -> object:
        admitted.append(kwargs["edges"])
        return admit_view(*args, **kwargs)

    monkeypatch.setattr(engram_view_batch_sql, "json_object_items", record_transfer)
    monkeypatch.setattr(engram_view_batch_sql, "admitted_batch_view", record_admission)

    (item,) = await backend.store.get_engram_view_batch(
        subject=engram_subject, **_KEYS, scope=_SCOPE, matches=matches
    )

    assert (item.record, item.view) == (record, None)
    assert (transferred, admitted) == ([129], [None])


@pytest.mark.asyncio
async def test_batch_stages_only_parents_matching_the_scope_and_cited_reference(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=await _command(backend.rows)
    )
    (match,) = await backend.matches(engram_subject, record)
    uncited = match.model_copy(
        update={
            "matched_ref": CellEdgeRevisionRef(
                edge_id=uuid4(), revision_id=uuid4(), content_hash="f" * 64
            )
        }
    )
    elsewhere = SearchScope(mode="exact", path="project.other")

    for scope, requested, staged in (
        (_SCOPE, match, record),
        (elsewhere, match, None),
        (_SCOPE, uncited, None),
    ):
        (item,) = await backend.store.get_engram_view_batch(
            subject=engram_subject, **_KEYS, scope=scope, matches=(requested,)
        )
        assert item.record == staged
        assert (item.view is None) == (staged is None)


_RECEIPTS, _DEPENDENCIES = "engram_edge_subject_receipts", "engram_dependencies"


async def _statement_counts(
    backend: _Backend, subject: EngramVerifiedSubject, *, edge_count: int
) -> dict[str, tuple[int, int, int]]:
    """Count SELECTs, receipt INSERTs, and dependency INSERTs on every receipt path."""
    viewed, curated, proposed, owned = [
        await _command(backend.rows, edge_count=edge_count) for _ in range(4)
    ]
    proposal = _proposal(proposed)
    service, owner, commit = await _service_commit(backend, owned)
    record = await backend.curator.curate_engram_candidate(subject=subject, **_KEYS, command=viewed)
    matches = await backend.matches(subject, record) if edge_count else ()
    curate = partial(backend.store.curate_engram, subject=subject, **_KEYS, command=curated)
    propose = partial(backend.store.propose_engram, subject=subject, **_KEYS, proposal=proposal)
    curate_owned = partial(
        backend.store.curate_owned_engram,
        subject=service,
        owner=owner,
        command=owned,
        operation_commit=commit,
    )
    paths: dict[str, Callable[[], Coroutine[object, object, object]]] = {
        "curate": curate,
        "curate_replay": curate,
        "propose": propose,
        "propose_replay": propose,
        "service": curate_owned,
        "service_replay": curate_owned,
        "materialize": partial(
            backend.store.materialize_engram_view_edge_rows,
            subject=subject,
            tenant_id="tenant-a",
            record=record,
        ),
        "single_view": partial(backend.stored_view, subject, record),
        "batch_view": partial(
            backend.store.get_engram_view_batch,
            subject=subject,
            **_KEYS,
            scope=_SCOPE,
            matches=matches,
        ),
    }
    counts: dict[str, tuple[int, int, int]] = {}
    for name, path in paths.items():
        backend.rows.statements.clear()
        assert await path() is not None
        issued = [" ".join(sql.split()) for sql in backend.rows.statements]
        selects, receipts, dependencies = (
            sum(sql.startswith(prefix) for sql in issued)
            for prefix in ("SELECT ", f"INSERT INTO {_RECEIPTS} ", f"INSERT INTO {_DEPENDENCIES} ")
        )
        counts[name] = (selects, receipts, dependencies)
    return counts


@pytest.mark.asyncio
async def test_resolution_query_count_is_independent_of_cited_evidence(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    edge_free, few, many = [
        await _statement_counts(backend, engram_subject, edge_count=count) for count in (0, 2, 4)
    ]

    assert few == many
    writes = {name: counts[1:] for name, counts in few.items()}
    fresh = ("curate", "propose", "service")
    assert writes == {name: (1, 1) if name in fresh else (0, 0) for name in few}
    assert {edge_free[name][1:] for name in fresh} == {(0, 1)}
    assert [few[name][0] for name in ("materialize", "single_view", "batch_view")] == [3, 5, 2]


@pytest.mark.asyncio
async def test_a_receipt_write_failing_part_way_rolls_back_every_row(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    command = await _command(backend.rows)
    last = max(
        str(edge.edge_id) for edge in command.evidence_refs if edge.kind == "cell_edge_revision"
    )
    backend.execute(
        f"""CREATE TRIGGER fail_last_receipt BEFORE INSERT ON engram_edge_subject_receipts
            WHEN NEW.edge_id = '{last}' BEGIN SELECT RAISE(ABORT, 'failed part way'); END"""
    )
    counts = backend.counts()

    for write in (
        lambda: backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command),
        lambda: backend.store.propose_engram(
            subject=engram_subject, **_KEYS, proposal=_proposal(command)
        ),
    ):
        with pytest.raises(sqlite3.IntegrityError, match="failed part way"):
            await write()
        assert backend.counts() == counts


def _leaves(value: object, path: str = "$") -> list[tuple[str, object]]:
    """List every scalar of one persisted receipt with its JSON path."""
    if is_object_dict(value):
        return [leaf for key, item in value.items() for leaf in _leaves(item, f"{path}.{key}")]
    if is_object_list(value):
        return [leaf for n, item in enumerate(value) for leaf in _leaves(item, f"{path}[{n}]")]
    return [(path, value)]


def _altered(value: object) -> str:
    """Return a different scalar, keeping identifiers, digests, and vocabularies well formed."""
    text = str(value)
    vocabulary = {"SUPPORTS": "OPPOSES", "tenant": "private", "source_cell_id": "target_cell_id"}
    if text in vocabulary:
        return vocabulary[text]
    if re.fullmatch(r"[0-9a-f-]{36}", text):
        return str(UUID(int=1))
    digest = re.sub(r"[0-9a-f]{64}$", "f" * 64, text)
    return digest if digest != text else f"{text}x"


@pytest.mark.asyncio
async def test_every_persisted_receipt_field_is_bound_to_current_evidence(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=await _command(backend.rows)
    )
    ((edge_id, stored),) = backend.execute(
        "SELECT edge_id, receipt_json FROM engram_edge_subject_receipts ORDER BY edge_id LIMIT 1"
    )
    update = "UPDATE engram_edge_subject_receipts SET receipt_json = {} WHERE edge_id = ?"
    leaves = _leaves(json.loads(str(stored)))
    assert {path.rsplit(".", 1)[-1] for path, _ in leaves} >= {
        "manifest_hash",
        "source_id",
        "cell_id",
        "association",
        "owner_user_id",
    }

    for path, value in leaves:
        assert _altered(value) != value
        backend.execute(
            update.format("json_set(receipt_json, ?, ?)"), path, _altered(value), edge_id
        )
        assert await backend.read_views(engram_subject, record) == (None, None), path
        with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
            await backend.store.materialize_engram_view_edge_rows(
                subject=engram_subject, tenant_id="tenant-a", record=record
            )
        backend.execute(update.format("?"), stored, edge_id)
    for view in await backend.read_views(engram_subject, record):
        assert _served_edge_rows(view) == _edge_rows(record)


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ("postgres",), indirect=True)
async def test_postgres_reads_use_one_lock_free_snapshot_and_writes_keep_their_locks(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    trace, _ = _trace(backend)
    command, fresh = [
        seeded.model_copy(update={"evidence_refs": (*seeded.evidence_refs, trace)})
        for seeded in (await _command(backend.rows), await _command(backend.rows))
    ]
    proposal = _proposal(command)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    await backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal)
    matches = await backend.matches(engram_subject, record)
    owned = await _command(backend.rows)
    service, owner, commit = await _service_commit(backend, owned)
    curate_owned = partial(
        backend.store.curate_owned_engram,
        subject=service,
        owner=owner,
        command=owned,
        operation_commit=commit,
    )

    for snapshot, locks, path in (
        (
            True,
            0,
            lambda: backend.store.materialize_engram_view_edge_rows(
                subject=engram_subject, tenant_id="tenant-a", record=record
            ),
        ),
        (True, 0, lambda: backend.stored_view(engram_subject, record)),
        (
            True,
            0,
            lambda: backend.store.get_engram_view_batch(
                subject=engram_subject, **_KEYS, scope=_SCOPE, matches=matches
            ),
        ),
        (
            False,
            4,
            lambda: backend.store.curate_engram(subject=engram_subject, **_KEYS, command=fresh),
        ),
        (
            False,
            4,
            lambda: backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command),
        ),
        (
            False,
            4,
            lambda: backend.store.propose_engram(
                subject=engram_subject, **_KEYS, proposal=proposal
            ),
        ),
        (False, 3, curate_owned),  # Service evidence has no execution trace to lock.
        (False, 0, curate_owned),  # Its committed replay writes nothing, so it locks nothing.
    ):
        backend.log.snapshots.clear()
        backend.log.statements.clear()
        _ = await path()  # A trace-citing Engram has no View, but every path resolves its evidence.
        locked = {
            table
            for sql in backend.log.statements
            for table in ("cell_sources", "cells AS cell", "cell_edges", "execution_traces")
            if "FOR SHARE" in sql and f"FROM {table}" in sql
        }
        assert backend.log.snapshots == [snapshot]
        assert len(locked) == locks


class _RecordingConnection:
    """Accept statements without a server, in the order the connection owner sends them."""

    closed = False

    def __init__(self) -> None:
        self.statements: list[str] = []

    async def execute(self, query: object, _params: object = None) -> None:
        self.statements.append(str(query))

    async def commit(self) -> None:
        self.statements.append("COMMIT")

    async def rollback(self) -> None:
        self.statements.append("ROLLBACK")


@pytest.mark.asyncio
@pytest.mark.parametrize("repeatable_read", (True, False))
async def test_postgres_snapshot_is_set_before_the_tenant_context(
    monkeypatch: pytest.MonkeyPatch, repeatable_read: bool
) -> None:
    store = PostgresBrainStore(dsn="postgresql://unused")
    recording = _RecordingConnection()

    class Pool:
        @asynccontextmanager
        async def connection(self) -> AsyncGenerator[_RecordingConnection]:
            yield recording

    async def pool() -> Pool:
        return Pool()

    monkeypatch.setattr(store, "_get_pool", pool)
    async with await store.tenant_connection("tenant-a", "user-a", repeatable_read=repeatable_read):
        pass

    snapshot = ["SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"]
    expected = [*(snapshot if repeatable_read else []), "SET LOCAL ROLE brain_app"]
    assert recording.statements[: len(expected)] == expected
    assert "set_config" in recording.statements[len(expected)]
    assert recording.statements[-1] == "COMMIT"


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ("supporting_cell", "deleted_source", "edge_evidence"))
async def test_batch_isolates_a_parent_with_invalid_current_evidence(
    backend: _Backend, engram_subject: EngramVerifiedSubject, invalid: str
) -> None:
    supporting = await _cell(backend.rows)
    commands = (await _command(backend.rows, supporting=supporting), await _command(backend.rows))
    records = [
        await backend.curator.curate_engram_candidate(
            subject=engram_subject, **_KEYS, command=command
        )
        for command in commands
    ]
    matches = [
        match for record in records for match in await backend.matches(engram_subject, record)
    ]
    change = {
        "supporting_cell": "UPDATE cell_sources SET visibility = 'user' "
        "WHERE source_id = (SELECT source_id FROM cells WHERE id = ?)",
        "deleted_source": "UPDATE cell_sources SET state = 'deleted' "
        "WHERE source_id = (SELECT source_id FROM cells WHERE id = ?)",
        "edge_evidence": "UPDATE cell_edge_revisions SET evidence_refs = '[1]' "
        "WHERE instr(review, ?) > 0",
    }
    backend.execute(change[invalid], str(supporting))

    broken, healthy = await backend.store.get_engram_view_batch(
        subject=engram_subject, **_KEYS, scope=_SCOPE, matches=matches
    )

    assert (broken.record, broken.view) == (records[0], None)
    assert _served_edge_rows(healthy.view) == _edge_rows(records[1])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "forgery",
    (
        "added_row",
        "altered_relation",
        "altered_with_receipt",
        "removed_row",
        "removed_row_and_ref",
        "reordered_rows",
    ),
)
async def test_views_diverging_from_persisted_receipts_are_unavailable(
    backend: _Backend, engram_subject: EngramVerifiedSubject, forgery: str
) -> None:
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=await _command(backend.rows)
    )
    view, _ = await backend.read_views(engram_subject, record)
    assert view is not None
    rows = view.decoded_sections()[0].rows
    edge = _edge_rows(record)[-1]
    altered = edge.model_copy(update={"relation": CellRelation.OPPOSES})
    forged_rows = {
        "added_row": (*rows, edge.model_copy(update={"edge_id": uuid4()})),
        "altered_relation": (*rows[:-1], altered),
        "altered_with_receipt": (*rows[:-1], altered),
        "removed_row": rows[:-1],
        "removed_row_and_ref": rows[:-1],
        "reordered_rows": (*rows[:-2], rows[-1], rows[-2]),
    }[forgery]
    payload = EngramViewEvidenceSection(rows=forged_rows).model_dump_json()
    section = EngramViewSection(
        payload=payload,
        content_hash=sha256(payload.encode()).hexdigest(),
        token_count=1,
        source_rows=len(forged_rows),
    )
    forged = view.model_copy(update={"sections": (section,)})
    if forgery == "removed_row_and_ref":
        kept = tuple(
            ref
            for ref in view.references
            if not (isinstance(ref, CellEdgeRevisionRef) and ref.edge_id == edge.edge_id)
        )
        assert len(kept) == len(view.references) - 1
        forged = forged.model_copy(update={"references": kept})
    forged = forged.model_copy(update={"content_hash": forged.canonical_digest()})
    await backend.store.put_engram_view(tenant_id="tenant-a", parent=record, view=forged)
    if forgery == "altered_with_receipt":
        backend.execute(
            "UPDATE engram_edge_subject_receipts "
            f"SET receipt_json = {_TAMPERS['wrong_relation']} WHERE edge_id = ?",
            str(edge.edge_id),
        )

    assert await backend.stored_view(engram_subject, record) is None
    assert await backend.read_views(engram_subject, record) == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("field", tuple(_KEYS))
async def test_subject_mismatch_fails_closed_on_every_transition(
    backend: _Backend,
    engram_subject: EngramVerifiedSubject,
    engram_subject_factory: EngramSubjectFactory,
    field: str,
) -> None:
    command = await _command(backend.rows)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    foreign = engram_subject_factory(
        *(f"other-{key}" if key == field else str(value) for key, value in _KEYS.items())
    )
    fresh = command.model_copy(update={"operation_id": uuid4(), "markdown": "# Foreign"})
    matches = await backend.matches(engram_subject, record)
    counts = backend.counts()

    for transition in (
        lambda: backend.curator.curate_engram_candidate(subject=foreign, **_KEYS, command=fresh),
        lambda: backend.store.curate_engram(subject=foreign, **_KEYS, command=command),
        lambda: backend.store.curate_engram(subject=foreign, **_KEYS, command=fresh),
        lambda: backend.curator.propose_engram(
            subject=foreign, **_KEYS, proposal=_proposal(command)
        ),
        lambda: backend.store.propose_engram(subject=foreign, **_KEYS, proposal=_proposal(command)),
        lambda: backend.curator.get_engram_view(
            subject=foreign, **_KEYS, request=_view_request(record)
        ),
        lambda: backend.stored_view(foreign, record),
        lambda: backend.store.get_engram_view_batch(
            subject=foreign, **_KEYS, scope=_SCOPE, matches=matches
        ),
        lambda: backend.store.materialize_engram_view_edge_rows(
            subject=foreign, tenant_id="tenant-a", record=record
        ),
    ):
        with pytest.raises((BrainValidationError, SecurityError)):
            await transition()
    assert backend.counts() == counts


@pytest.mark.asyncio
@pytest.mark.parametrize("tamper", (*_WELL_FORMED_TAMPERS, *_ROW_TAMPERS))
async def test_service_owned_engram_materializes_and_replays_exact_receipts(
    backend: _Backend, engram_subject: EngramVerifiedSubject, tamper: str
) -> None:
    command = await _command(backend.rows)
    subject, owner, commit = await _service_commit(backend, command)

    outcome = await backend.curator.curate_owned_engram_candidate_with_outcome(
        subject=subject, owner=owner, command=command, operation_commit=commit
    )

    record = outcome.unwrap_public_record()
    assert outcome.projection is not None
    assert _served_edge_rows(outcome.projection.view) == _edge_rows(record)
    with pytest.raises(BrainValidationError, match="does not match owner"):
        await backend.store.materialize_engram_view_edge_rows(
            subject=engram_subject, tenant_id="tenant-a", record=record
        )
    replay = partial(
        backend.store.curate_owned_engram,
        subject=subject,
        owner=owner,
        command=command,
        operation_commit=commit,
    )
    assert await replay() == record
    assert _served_edge_rows(await backend.stored_view(subject, record)) == _edge_rows(record)
    _tamper(backend, tamper)
    counts = backend.counts()
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await replay()
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await backend.store.materialize_engram_view_edge_rows(
            subject=subject, tenant_id="tenant-a", record=record
        )
    assert await backend.stored_view(subject, record) is None
    assert backend.counts() == counts


async def _change_evidence(
    rows: SqliteBrainStore, change: str, edge: EdgeFixture, target: SourceCellFixture
) -> None:
    if change == "edge_revised":
        _ = await advance_edge(rows, edge)
    elif change == "source_advanced":
        _ = await advance_source_cell(rows, target)
    else:
        await delete_source_cell(rows, target)


_EVIDENCE_CHANGES = ("edge_revised", "source_advanced", "source_deleted")


@pytest.mark.asyncio
@pytest.mark.parametrize("change", _EVIDENCE_CHANGES)
async def test_a_draft_stored_without_receipts_replays_until_its_evidence_changes(
    backend: _Backend, engram_subject: EngramVerifiedSubject, change: str
) -> None:
    command, edge, target = await _single_edge_command(backend.rows)
    proposal = _proposal(command)
    propose = partial(backend.store.propose_engram, subject=engram_subject, **_KEYS)
    draft = await propose(proposal=proposal)
    _tamper(backend, "deleted")

    counts = backend.counts()
    assert await propose(proposal=proposal) == draft
    with pytest.raises(BrainValidationError, match="different request"):
        await propose(proposal=proposal.model_copy(update={"markdown": "# Another request"}))
    assert backend.counts() == counts

    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    receipts = "SELECT engram_id FROM engram_edge_subject_receipts"
    assert backend.execute(receipts) == [(str(record.engram_id),)]
    for view in await backend.read_views(engram_subject, record):
        assert _served_edge_rows(view) == _edge_rows(record)

    await _change_evidence(backend.rows, change, edge, target)
    with pytest.raises(BrainValidationError, match="current"):
        await propose(proposal=proposal)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", _EVIDENCE_CHANGES)
async def test_committed_service_replay_rejects_evidence_changed_after_its_commit(
    backend: _Backend, change: str
) -> None:
    command, edge, target = await _single_edge_command(backend.rows)
    subject, owner, commit = await _service_commit(backend, command)
    replay = partial(
        backend.store.curate_owned_engram,
        subject=subject,
        owner=owner,
        command=command,
        operation_commit=commit,
    )
    assert await replay() == await replay()

    await _change_evidence(backend.rows, change, edge, target)
    counts = backend.counts()

    with pytest.raises(BrainValidationError, match="current"):
        await replay()
    assert backend.counts() == counts


@pytest.mark.asyncio
async def test_celledge_dependencies_without_a_subject_roll_back_the_write(
    backend: _Backend, engram_subject: EngramVerifiedSubject, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposal = _proposal(await _command(backend.rows))
    name = "_persist_engram_dependencies"
    persist: Callable[..., object] = getattr(backend.store, name)

    def persist_without_subject(*args: object, **kwargs: object) -> object:
        return persist(*args, **{**kwargs, "subject": None})

    monkeypatch.setattr(backend.store, name, persist_without_subject)
    counts = backend.counts()

    with pytest.raises(BrainValidationError, match="require a verified subject"):
        await backend.store.propose_engram(subject=engram_subject, **_KEYS, proposal=proposal)
    assert backend.counts() == counts


@pytest.mark.asyncio
async def test_generation_never_truncates_or_drops_celledge_rows(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "receipts.sqlite3"))
    record = await store.curate_engram(
        subject=engram_subject, **_KEYS, command=await _command(store)
    )
    edges = _edge_rows(record)
    settings = EngramViewPolicySettings(
        enabled=True, max_index_bytes=1_000_000, max_sections=16, max_fidelity_delta=0
    )

    def view(cells: int, rows: tuple[EngramViewEvidenceCellEdge, ...]) -> EngramViewIndex | None:
        dependency = record.provenance.dependencies[0]
        provenance = record.provenance.model_copy(
            update={
                "dependencies": tuple(
                    dependency.model_copy(update={"cell_id": uuid4()}) for _ in range(cells)
                )
            }
        )
        parent = record.model_copy(update={"provenance": provenance})
        return generate_engram_view(parent, settings, edge_rows=rows).view

    assert _served_edge_rows(view(126, edges)) == edges
    assert view(127, edges) is None
    assert view(1, edges[:1]) is None
    assert view(1, (*edges, edges[0].model_copy(update={"edge_id": uuid4()}))) is None


@pytest.mark.asyncio
async def test_edge_free_engram_rejects_an_orphan_receipt(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    command = await _command(backend.rows)
    await backend.store.curate_engram(subject=engram_subject, **_KEYS, command=command)
    edge_free = command.model_copy(
        update={"operation_id": uuid4(), "markdown": "# Edge free", "evidence_refs": ()}
    )
    record = await backend.store.curate_engram(subject=engram_subject, **_KEYS, command=edge_free)
    materialize = partial(
        backend.store.materialize_engram_view_edge_rows,
        subject=engram_subject,
        tenant_id="tenant-a",
        record=record,
    )
    assert await materialize() == ()
    stale = record.provenance.model_copy(update={"dependency_hash": "f" * 64})
    with pytest.raises(BrainValidationError, match="no longer current"):
        await materialize(record=record.model_copy(update={"provenance": stale}))

    backend.execute("UPDATE engram_edge_subject_receipts SET engram_id = ?", str(record.engram_id))
    with pytest.raises(BrainValidationError, match="CellEdge"):
        await materialize()


@pytest.mark.asyncio
async def test_batch_endpoints_must_equal_the_persisted_provenance(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "receipts.sqlite3"))
    record = await store.curate_engram(
        subject=engram_subject, **_KEYS, command=await _command(store)
    )
    live = {item.cell_id: item for item in record.provenance.dependencies}
    source, target = tuple(live)[:2]
    edge = EngramEdgeDependencyReceipt(
        uuid4(), uuid4(), "f" * 64, source, target, CellRelation.SUPPORTS
    )
    resolve = partial(edge_evidence_receipts.batch_resolved_dependencies, record, edges=(edge,))
    current = {item.cell_id for item in resolve(live_cells=live).current_dependencies}
    assert current == {source, target}

    drifted = live[target].model_copy(update={"content_hash": f"sha256:{'f' * 64}"})
    with pytest.raises(BrainValidationError, match="no longer current"):
        resolve(live_cells={**live, target: drifted})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    (
        None,
        "UPDATE engrams SET eligibility = 'blocked'",
        "UPDATE engrams SET current_revision = 2",
        f"UPDATE engram_revisions SET source_hash = '{'f' * 64}'",
        f"UPDATE engram_revisions SET content_hash = '{'f' * 64}'",
    ),
    ids=("archived", "eligibility", "revision", "source_hash", "content_hash"),
)
async def test_single_view_admits_its_parent_inside_the_view_snapshot(
    backend: _Backend,
    engram_subject: EngramVerifiedSubject,
    monkeypatch: pytest.MonkeyPatch,
    change: str | None,
) -> None:
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=await _command(backend.rows)
    )
    view = await backend.stored_view(engram_subject, record)
    assert view is not None
    backend.execute("DELETE FROM engram_view_sections")
    backend.execute("DELETE FROM engram_view_indexes")
    read_view = backend.store.get_engram_view
    authorized: list[EngramRecord] = []

    async def publish_after_the_parent_changes(
        *, parent: EngramRecord, **pins: object
    ) -> EngramViewIndex | None:
        """Run one peer's writes after the parent was authorized and before its View is read."""
        authorized.append(parent)
        if change is None:
            _ = await backend.rows.archive_engram(
                **_KEYS,
                command=ArchiveEngramInput(
                    engram_id=record.engram_id, expected_revision=1, operation_id=uuid4()
                ),
            )
        else:
            db = sqlite3.connect(backend.rows.db_path)
            try:
                db.execute("PRAGMA ignore_check_constraints = ON")
                assert db.execute(change).rowcount == 1
                db.commit()
            finally:
                db.close()
        await backend.rows.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
        return await partial(read_view, parent=parent, **pins)()

    monkeypatch.setattr(backend.store, "get_engram_view", publish_after_the_parent_changes)

    served = await backend.curator.get_engram_view(
        subject=engram_subject, **_KEYS, request=_view_request(record)
    )

    assert authorized == [record]
    assert backend.execute("SELECT COUNT(*) FROM engram_view_indexes") == [(1,)]
    assert served is None


@pytest.mark.asyncio
async def test_single_view_of_a_parent_purged_after_authorization_is_absent(
    backend: _Backend, engram_subject: EngramVerifiedSubject, monkeypatch: pytest.MonkeyPatch
) -> None:
    command, _, target = await _single_edge_command(backend.rows)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject, **_KEYS, command=command
    )
    assert await backend.stored_view(engram_subject, record) is not None
    read_view = backend.store.get_engram_view
    authorized: list[EngramRecord] = []

    async def read_after_purge(*, parent: EngramRecord, **pins: object) -> EngramViewIndex | None:
        """Purge a cited endpoint after the parent was authorized and before its View is read."""
        authorized.append(parent)
        await purge(
            backend.rows,
            tenant_id="tenant-a",
            source=target.source,
            revision_id=target.revision_id,
            max_dependency_rows=50_000,
            scope_path=_SCOPE.path,
        )
        return await partial(read_view, parent=parent, **pins)()

    monkeypatch.setattr(backend.store, "get_engram_view", read_after_purge)

    for _ in range(2):  # The racing read and a later one must answer alike.
        assert (
            await backend.curator.get_engram_view(
                subject=engram_subject, **_KEYS, request=_view_request(record)
            )
            is None
        )
    assert authorized == [record]
    assert backend.execute("SELECT COUNT(*) FROM engrams") == [(0,)]


@pytest.mark.asyncio
async def test_batch_denies_only_the_parent_whose_owner_evidence_is_outdated(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    records: list[EngramRecord] = []
    synapses: list[EngramEvidenceUuidRef] = []
    matches: list[ResolveEngramsByEvidenceRefsMatch] = []
    for owner_refs in (0, 1, 3):
        seeded = await _command(backend.rows)
        cited = [await _synapse(backend) for _ in range(owner_refs)]
        synapses.extend(cited[-1:])
        record = await backend.curator.curate_engram_candidate(
            subject=engram_subject,
            **_KEYS,
            command=seeded.model_copy(
                update={
                    "evidence_refs": (
                        *seeded.evidence_refs,
                        *cited,
                        *([_trace(backend)[0]] if cited else ()),
                    )
                }
            ),
        )
        records.append(record)
        matches.extend(await backend.matches(engram_subject, record))

    async def read(
        requested: Sequence[ResolveEngramsByEvidenceRefsMatch],
    ) -> tuple[list[EngramRecord | None], int]:
        """Return the batch parents, in order, with the SELECT statements they took."""
        backend.rows.statements.clear()
        batch = await backend.store.get_engram_view_batch(
            subject=engram_subject, **_KEYS, scope=_SCOPE, matches=requested
        )
        issued = sum(sql.lstrip().startswith("SELECT ") for sql in backend.rows.statements)
        return [item.record for item in batch], issued

    async def authoritative() -> list[EngramRecord | None]:
        return [
            await backend.curator.get_engram(
                subject=engram_subject, **_KEYS, engram_id=str(record.engram_id), scope=_SCOPE
            )
            for record in records
        ]

    assert await read(matches[:1]) == (records[:1], 2)
    assert await read(matches[1:2]) == (records[1:2], 5)
    assert await read(matches) == (records, 5)
    assert await authoritative() == records

    for denied, outdate in (
        (
            {1},
            lambda: backend.rows.update_synapse_q(
                tenant_id="tenant-a", synapse_id=str(synapses[0].id), status="outdated"
            ),
        ),
        (
            {1, 2},
            lambda: backend.rows.update_synapse_q(
                tenant_id="tenant-a", synapse_id=str(synapses[1].id), status="outdated"
            ),
        ),
    ):
        assert await outdate() is not None
        expected = [None if n in denied else record for n, record in enumerate(records)]
        assert (await read(matches))[0] == expected
        assert await authoritative() == expected


@pytest.mark.asyncio
async def test_batch_denies_a_parent_whose_execution_owner_changed_hands(
    backend: _Backend, engram_subject: EngramVerifiedSubject
) -> None:
    seeded = await _command(backend.rows)
    trace, _ = _trace(backend)
    record = await backend.curator.curate_engram_candidate(
        subject=engram_subject,
        **_KEYS,
        command=seeded.model_copy(update={"evidence_refs": (*seeded.evidence_refs, trace)}),
    )
    matches = await backend.matches(engram_subject, record)

    for column, value in (("user_id", "user-b"), ("payload_digest", "b" * 64)):
        ((stored,),) = backend.execute(f"SELECT {column} FROM execution_traces")
        for current, expected in ((value, None), (stored, record)):
            backend.execute(f"UPDATE execution_traces SET {column} = ?", current)
            (item,) = await backend.store.get_engram_view_batch(
                subject=engram_subject, **_KEYS, scope=_SCOPE, matches=matches
            )
            assert item.record == expected, column
