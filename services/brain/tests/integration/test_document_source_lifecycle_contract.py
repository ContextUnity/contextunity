"""SDK-to-Brain-to-SQLite contract for canonical source document lifecycle."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core import ContextToken, contextunit_pb2
from contextunity.core.cell_source import (
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentationSourceRef,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin

from contextunity.brain.service.handlers import cell_write
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


class _Service(CellWriteHandlersMixin):
    pass


class _AbortContext:
    """Minimal runtime-compatible gRPC context for asserting mapped handler errors."""

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        _ = metadata

    async def abort(self, code: object, details: str) -> None:
        _ = code
        raise RuntimeError(details)

    def set_code(self, code: object) -> None:
        _ = code

    def set_details(self, details: str) -> None:
        _ = details

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


class _Stub:
    def __init__(self, service: _Service) -> None:
        self._service = service

    async def IngestDocument(self, request: object, metadata: object = ()) -> object:
        _ = metadata
        return await self._service.IngestDocument(request, _AbortContext())

    async def DeleteDocument(self, request: object, metadata: object = ()) -> object:
        _ = metadata
        return await self._service.DeleteDocument(request, _AbortContext())


class _Client(KnowledgeMixin):
    def __init__(self, stub: _Stub) -> None:
        self._stub = stub
        self._cu_pb2 = contextunit_pb2

    def _get_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


@pytest.mark.asyncio
async def test_document_source_lifecycle_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A strict source command commits its source, revision, manifest, and Cell."""
    operation_id = "11111111-1111-4111-8111-111111111111"
    command = {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": operation_id,
        "subject": {"tenant_id": "_doc", "user_id": None},
        "expected_revision_id": None,
        "reactivate_deleted": False,
        "source": {
            "source_family": "documentation",
            "source_path": "docs/proof.md",
        },
        "scope_path": "docs.proof",
        "visibility": "tenant",
        "normalization_profile": {
            "profile_id": "documentation-symbols",
            "profile_version": "1.0.0",
        },
        "records": [
            {
                "record_key": "root",
                "search_text": "canonical contract proof",
                "presentation": {
                    "kind": "documentation",
                    "source_path": "docs/proof.md",
                    "symbol": "root",
                    "doc_type": "architecture",
                },
            }
        ],
    }
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    service = _Service.__new__(_Service)
    service.storage = store
    service.embedder = None
    token = ContextToken(
        token_id="contract-proof",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)

    result = await _Client(_Stub(service)).ingest_document(command=command)
    result_payload = result.model_dump(mode="json")

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        required = {
            "cell_sources",
            "cell_source_revisions",
            "cell_source_revision_cells",
        }
        assert required <= tables
        assert result_payload["schema"] == "contextunity.cell-source-result/v1"
        assert result_payload["outcome"] == "created"
        assert result_payload["state"] == "active"
        assert result_payload["record_count"] == 1
        source = connection.execute(
            "SELECT source_id, state, current_revision_id, revision_number "
            "FROM cell_sources WHERE tenant_id=? AND source_family=? AND source_key=?",
            ("_doc", "documentation", "docs/proof.md"),
        ).fetchone()
        assert source is not None and source[1:] == (
            "active",
            result_payload["revision_id"],
            1,
        )
        revision = connection.execute(
            "SELECT operation_id, applied_outcome, result_state, record_count "
            "FROM cell_source_revisions WHERE revision_id=?",
            (result_payload["revision_id"],),
        ).fetchone()
        assert revision == (operation_id, "created", "active", 1)
        manifest = connection.execute(
            "SELECT record_key, cell_id FROM cell_source_revision_cells "
            "WHERE revision_id=? ORDER BY ordinal",
            (result_payload["revision_id"],),
        ).fetchall()
        assert len(manifest) == 1 and manifest[0][0] == "root"
        cell = connection.execute(
            "SELECT source_id, source_revision_id, source_record_key FROM cells WHERE id=?",
            (manifest[0][1],),
        ).fetchone()
        assert cell == (source[0], result_payload["revision_id"], "root")

    deleted = await _Client(_Stub(service)).delete_document(
        command=DeleteCellSourceCommand(
            operation_id=UUID("22222222-2222-4222-8222-222222222222"),
            subject=CellSourceSubject(tenant_id="_doc"),
            source=DocumentationSourceRef(source_path="docs/proof.md"),
            expected_revision_id=result.revision_id,
        )
    )
    assert deleted.outcome == "deleted"
    assert deleted.previous_revision_id == result.revision_id
    assert await store.query_cells(tenant_id="_doc") == []
    assert await store.get_cell(tenant_id="_doc", cell_id=manifest[0][1]) is None

    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT state, current_revision_id, revision_number FROM cell_sources "
            "WHERE tenant_id=? AND source_key=?",
            ("_doc", "docs/proof.md"),
        ).fetchone() == ("deleted", str(deleted.revision_id), 2)

    reactivation = {
        **command,
        "operation_id": "77777777-7777-4777-8777-777777777777",
        "expected_revision_id": str(deleted.revision_id),
        "reactivate_deleted": True,
    }
    no_docs_write = ContextToken(
        token_id="contract-proof-without-docs-write",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: no_docs_write)
    with pytest.raises(Exception, match="docs:write"):
        await _Client(_Stub(service)).ingest_document(command=reactivation)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT state, current_revision_id, revision_number FROM cell_sources "
            "WHERE tenant_id=? AND source_key=?",
            ("_doc", "docs/proof.md"),
        ).fetchone() == ("deleted", str(deleted.revision_id), 2)
        assert connection.execute("SELECT COUNT(*) FROM cell_source_revisions").fetchone() == (2,)

    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    reactivated = await _Client(_Stub(service)).ingest_document(command=reactivation)
    assert reactivated.outcome == "reactivated"
    assert reactivated.previous_revision_id == deleted.revision_id
    assert reactivated.state == "active"


@pytest.mark.asyncio
async def test_unknown_normalization_profile_rejects_before_storage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unknown profiles must fail at the SDK-to-handler boundary before storage."""
    command = {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": "33333333-3333-4333-8333-333333333333",
        "subject": {"tenant_id": "_doc", "user_id": None},
        "expected_revision_id": None,
        "reactivate_deleted": False,
        "source": {
            "source_family": "documentation",
            "source_path": "docs/unknown-profile.md",
        },
        "scope_path": "docs.unknown_profile",
        "visibility": "tenant",
        "normalization_profile": {
            "profile_id": "unknown-profile",
            "profile_version": "1.0.0",
        },
        "records": [
            {
                "record_key": "root",
                "search_text": "must not be stored",
                "presentation": {
                    "kind": "documentation",
                    "source_path": "docs/unknown-profile.md",
                    "symbol": "root",
                    "doc_type": "architecture",
                },
            }
        ],
    }
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    service = _Service.__new__(_Service)
    service.storage = store
    service.embedder = None
    token = ContextToken(
        token_id="unknown-profile-contract-proof",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)

    with pytest.raises(Exception) as error:
        await _Client(_Stub(service)).ingest_document(command=command)
    assert "normalization profile" in str(error.value).lower()

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in {
            "cell_sources",
            "cell_source_revisions",
            "cell_source_revision_cells",
        } & tables:
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)


@pytest.mark.asyncio
async def test_profile_kind_mismatch_rejects_before_storage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A registered profile may not normalize a different source/presentation kind."""
    command = {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": "44444444-4444-4444-8444-444444444444",
        "subject": {"tenant_id": "_doc", "user_id": None},
        "expected_revision_id": None,
        "reactivate_deleted": False,
        "source": {
            "source_family": "documentation",
            "source_path": "docs/profile-kind-mismatch.md",
        },
        "scope_path": "docs.profile_kind_mismatch",
        "visibility": "tenant",
        "normalization_profile": {
            "profile_id": "knowledge",
            "profile_version": "1.0.0",
        },
        "records": [
            {
                "record_key": "root",
                "search_text": "must not be stored",
                "presentation": {
                    "kind": "documentation",
                    "source_path": "docs/profile-kind-mismatch.md",
                    "symbol": "root",
                    "doc_type": "architecture",
                },
            }
        ],
    }
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    service = _Service.__new__(_Service)
    service.storage = store
    service.embedder = None
    token = ContextToken(
        token_id="profile-kind-mismatch-contract-proof",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)

    with pytest.raises(Exception) as error:
        await _Client(_Stub(service)).ingest_document(command=command)
    assert "normalization profile" in str(error.value).lower()

    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in {
            "cell_sources",
            "cell_source_revisions",
            "cell_source_revision_cells",
        } & tables:
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)


@pytest.mark.asyncio
async def test_active_source_replacement_cannot_widen_visibility(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A narrowing replacement must become the head before the next CAS check."""
    command = {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": "55555555-5555-4555-8555-555555555555",
        "subject": {"tenant_id": "tenant-visibility", "user_id": "owner"},
        "expected_revision_id": None,
        "reactivate_deleted": False,
        "source": {
            "source_family": "ingestion",
            "ingestion_kind": "knowledge",
            "source_key": "visibility-proof",
        },
        "scope_path": "private.visibility_proof",
        "visibility": "tenant",
        "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
        "records": [
            {
                "record_key": "root",
                "search_text": "private canonical contract proof",
                "presentation": {"kind": "knowledge"},
            }
        ],
    }
    db_path = tmp_path / "brain.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path))
    service = _Service.__new__(_Service)
    service.storage = store
    service.embedder = None
    token = ContextToken(
        token_id="visibility-contract-proof",
        user_id="owner",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-visibility",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    client = _Client(_Stub(service))

    created = await client.ingest_document(command=command)
    narrowing = {
        **command,
        "operation_id": "66666666-6666-4666-8666-666666666666",
        "expected_revision_id": str(created.revision_id),
        "visibility": "user",
    }
    narrowed = await client.ingest_document(command=narrowing)
    widening = {
        **command,
        "operation_id": "77777777-7777-4777-8777-777777777777",
        "expected_revision_id": str(narrowed.revision_id),
        "visibility": "tenant",
    }

    with pytest.raises(Exception, match="widen visibility"):
        await client.ingest_document(command=widening)

    with sqlite3.connect(db_path) as connection:
        assert connection.execute(
            "SELECT state, visibility, current_revision_id, revision_number FROM cell_sources "
            "WHERE tenant_id=? AND source_key=?",
            ("tenant-visibility", "visibility-proof"),
        ).fetchone() == ("active", "user", str(narrowed.revision_id), 2)
        assert connection.execute("SELECT COUNT(*) FROM cell_source_revisions").fetchone() == (2,)
        assert connection.execute("SELECT COUNT(*) FROM cell_source_revision_cells").fetchone() == (
            2,
        )
        assert connection.execute("SELECT COUNT(*) FROM cells").fetchone() == (2,)
        assert connection.execute(
            "SELECT COUNT(*) FROM cell_source_revisions WHERE operation_id=?",
            (widening["operation_id"],),
        ).fetchone() == (0,)
