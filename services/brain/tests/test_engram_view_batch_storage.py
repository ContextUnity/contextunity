"""Bounded storage reads for authorized canonical Engram parents and Views."""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsMatch,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.search_cells import SearchScope
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_sqlite_test_support import command, source_managed_cell

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import (
    EngramViewPolicySettings,
    build_engram_view,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _TracingSqliteBrainStore(SqliteBrainStore):
    """Count the actual statements executed by a batch read."""

    def __init__(self, path: str) -> None:
        self.statements: list[str] = []
        super().__init__(path)

    def _get_connection(self) -> sqlite3.Connection:
        db = super()._get_connection()
        db.set_trace_callback(self.statements.append)
        return db


def _scope() -> SearchScope:
    return SearchScope(mode="exact", path="tenant.docs")


def _view_settings() -> EngramViewPolicySettings:
    return EngramViewPolicySettings(
        enabled=True,
        structured_codec_enabled=False,
        max_index_bytes=65_536,
        max_sections=16,
        minimum_savings_percent=18,
        max_fidelity_delta=0,
    )


async def _matches(
    store: SqliteBrainStore, subject: EngramVerifiedSubject, count: int
) -> tuple[tuple[EngramRecord, ...], tuple[ResolveEngramsByEvidenceRefsMatch, ...]]:
    refs: list[BrainCellResolutionRef] = []
    records: list[EngramRecord] = []
    for index in range(count):
        cell_id = source_managed_cell(store, scope_path="tenant.docs")
        refs.append(BrainCellResolutionRef(id=UUID(cell_id)))
        records.append(
            await store.curate_engram(
                subject=subject,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                command=command(cell_id=cell_id, markdown=f"# Curated topology {index}\n"),
            )
        )
    resolved = await store.resolve_engrams_by_evidence_refs(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=ResolveEngramsByEvidenceRefsRequest(
            evidence_refs=tuple(refs), scope=_scope(), limit=count
        ),
    )
    assert len(resolved.matches) == count
    return tuple(records), resolved.matches


@pytest.mark.asyncio
async def test_batch_returns_ordered_same_parent_fallback_and_stays_two_selects(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = _TracingSqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    records, matches = await _matches(store, subject, 2)
    for record in records[:1]:
        view_parent = record.model_copy(update={"markdown": "# Signals\n" * 40})
        view = build_engram_view(view_parent, _view_settings())
        assert view is not None
        await store.put_engram_view(tenant_id="tenant-a", parent=view_parent, view=view)

    store.statements.clear()
    batch = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=(matches[1], matches[0]),
    )

    assert tuple(item.match for item in batch) == (matches[1], matches[0])
    assert batch[0].record is not None
    assert batch[0].record.engram_id == records[1].engram_id
    assert batch[0].record.markdown == records[1].markdown
    assert batch[0].view is None
    assert batch[1].record is not None
    assert batch[1].record.engram_id == records[0].engram_id
    assert batch[1].view is not None
    assert (
        sum(statement.lstrip().upper().startswith("SELECT") for statement in store.statements) == 2
    )

    store.statements.clear()
    one = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=(matches[0],),
    )
    assert one[0].view is not None
    assert (
        sum(statement.lstrip().upper().startswith("SELECT") for statement in store.statements) == 2
    )


@pytest.mark.asyncio
async def test_batch_fails_closed_for_unservable_and_invalid_views(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    records, matches = await _matches(store, subject, 2)
    view_parent = records[0].model_copy(update={"markdown": "# Signals\n" * 40})
    view = build_engram_view(view_parent, _view_settings())
    assert view is not None
    unservable = view.model_copy(update={"status": "fidelity_failed", "pin_state": "pin_degraded"})
    unservable = unservable.model_copy(update={"content_hash": unservable.canonical_digest()})
    await store.put_engram_view(tenant_id="tenant-a", parent=view_parent, view=unservable)

    first = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=(matches[0], matches[1]),
    )
    assert first[0].record is not None and first[0].view is None
    assert first[1].record is not None and first[1].view is None

    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_view_indexes SET status = 'generated', pin_state = 'pin_set', content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
            ("f" * 64, "tenant-a", str(records[0].engram_id)),
        )
    invalid = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=(matches[0],),
    )
    assert invalid[0].record is not None and invalid[0].view is None

    await store.put_engram_view(tenant_id="tenant-a", parent=view_parent, view=view)
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_view_sections SET payload = ? WHERE tenant_id = ? AND engram_id = ?",
            ("{", "tenant-a", str(records[0].engram_id)),
        )
    invalid_section = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=(matches[0],),
    )
    assert invalid_section[0].record is not None and invalid_section[0].view is None


@pytest.mark.asyncio
async def test_batch_rejects_parent_with_a_stale_dependency(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")
    _, matches = await _matches(store, subject, 1)
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_dependencies SET source_manifest_hash = ? WHERE tenant_id = ? AND engram_id = ?",
            ("f" * 64, "tenant-a", str(matches[0].engram_id)),
        )

    batch = await store.get_engram_view_batch(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=_scope(),
        matches=matches,
    )

    assert batch[0].record is None
    assert batch[0].view is None


def test_postgres_batch_reader_keeps_the_two_select_rls_boundary() -> None:
    source = Path(
        "services/brain/src/contextunity/brain/storage/postgres/store/engram_views.py"
    ).read_text()
    tree = ast.parse(source)
    cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "EngramViewsMixin"
    )
    method = next(
        node
        for node in cls.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "get_engram_view_batch"
    )
    calls = [
        node
        for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "fetch_all_normalized"
    ]
    assert len(calls) == 2
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "tenant_connection"
        for node in ast.walk(method)
    )
