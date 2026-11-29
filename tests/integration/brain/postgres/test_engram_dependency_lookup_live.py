"""Live PostgreSQL parity for exact BrainCell Engram reverse lookups."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyKind,
    EngramDependencyLookup,
    EngramDependencyTarget,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import PgConnection, fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramRecord,
    ProposeEngramInput,
)
from contextunity.core.narrowing import as_int
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound, TokenBuilder

from .support import migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-lookup-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-lookup-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@dataclass(frozen=True)
class _SourceFixture:
    source_id: UUID
    source_revision_id: UUID
    cell_id: UUID
    content_hash: str
    manifest_hash: str


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore]:
    async with migrated_postgres_store(brain_test_dsn, f"engram_lookup_{uuid4().hex}") as store:
        yield store


async def _source_fixture(
    store: PostgresBrainStore, *, tenant_id: str, scope_path: str = "project.engram"
) -> _SourceFixture:
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=f"engram-lookup-{uuid4().hex}",
                source_uri="source://engram-lookup",
                kind="knowledge",
            ),
            scope_path=scope_path,
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source:1",
                    search_text="exact persisted source fixture",
                    title="engram-lookup.txt",
                    payload={"filename": "engram-lookup.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id, source_id=source.source_id, source_revision_id=source.revision_id
    )
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """SELECT cell.id::text AS cell_id, cell.content_hash, source.source_id::text AS source_id,
                      source.current_revision_id::text AS source_revision_id, revision.manifest_hash
               FROM cells AS cell
               JOIN cell_sources AS source
                 ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
               JOIN cell_source_revisions AS revision
                 ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                AND revision.revision_id = source.current_revision_id
               JOIN cell_source_revision_cells AS manifest
                 ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
                AND manifest.revision_id = source.current_revision_id AND manifest.cell_id::text = cell.id::text
                AND manifest.record_key = cell.source_record_key AND manifest.content_hash = cell.content_hash
               WHERE cell.tenant_id = %(tenant_id)s AND cell.id::text = %(cell_id)s
                 AND source.state = 'active' AND cell.source_revision_id = source.current_revision_id""",
            {"tenant_id": tenant_id, "cell_id": str(snapshot.members[0].manifest_cell_id)},
        )
    assert len(rows) == 1
    row = rows[0]
    return _SourceFixture(
        source_id=UUID(str(row["source_id"])),
        source_revision_id=UUID(str(row["source_revision_id"])),
        cell_id=UUID(str(row["cell_id"])),
        content_hash=str(row["content_hash"]),
        manifest_hash=str(row["manifest_hash"]),
    )


def _command(cell_id: UUID, *, markdown: str, target_scope: SearchScope | None = None) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown=markdown,
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.5,
        target_scope=target_scope or SearchScope(mode="tenant"),
    )


def _proposal(cell_id: UUID, *, markdown: str) -> ProposeEngramInput:
    return ProposeEngramInput(
        operation_id=uuid4(),
        markdown=markdown,
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.5,
    )


def _lookup(fixture: _SourceFixture, *, project_id: str = "project-a") -> EngramDependencyLookup:
    return EngramDependencyLookup(
        project_id=project_id,
        kind=EngramDependencyKind.BRAIN_CELL,
        dependency_id=fixture.cell_id,
        source_id=fixture.source_id,
        source_revision_id=fixture.source_revision_id,
        source_content_hash=fixture.content_hash,
        source_manifest_hash=fixture.manifest_hash,
    )


async def _engram_count(store: PostgresBrainStore, *, tenant_id: str) -> int:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(connection, "SELECT COUNT(*) AS count FROM engrams", {})
    assert len(rows) == 1
    return as_int(rows[0].get("count"))


@pytest.mark.asyncio
async def test_live_postgres_reverse_lookup_requires_exact_source_identity(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-lookup-{uuid4().hex}"
    fixture = await _source_fixture(postgres_store, tenant_id=tenant_id)
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project-a"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project-a",
        command=_command(fixture.cell_id, markdown="# Exact lookup"),
    )
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """SELECT project_id, dependency_kind, dependency_id, source_id, source_revision_id,
                      source_content_hash, source_manifest_hash
               FROM engram_dependencies WHERE engram_id = %(engram_id)s""",
            {"engram_id": str(created.engram_id)},
        )
    assert rows == [
        {
            "project_id": "project-a",
            "dependency_kind": "brain_cell",
            "dependency_id": str(fixture.cell_id),
            "source_id": str(fixture.source_id),
            "source_revision_id": str(fixture.source_revision_id),
            "source_content_hash": fixture.content_hash,
            "source_manifest_hash": fixture.manifest_hash,
        }
    ]
    lookup = _lookup(fixture)
    assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=lookup) == (
        EngramDependencyTarget(engram_id=created.engram_id, revision=created.revision),
    )
    for mismatch in (
        replace(lookup, source_id=uuid4()),
        replace(lookup, source_revision_id=uuid4()),
        replace(lookup, source_content_hash="sha256:" + "0" * 64),
        replace(lookup, source_manifest_hash="sha256:" + "1" * 64),
    ):
        assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=mismatch) == ()


@pytest.mark.asyncio
async def test_live_postgres_curator_applies_target_scope_before_writing(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-scope-{uuid4().hex}"
    outside = await _source_fixture(postgres_store, tenant_id=tenant_id, scope_path="project.outside")

    with pytest.raises(BrainValidationError, match="target scope"):
        await postgres_store.curate_engram(
            subject=_subject(tenant_id, "operator", "project-a"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project-a",
            command=_command(
                outside.cell_id,
                markdown="# Out of scope",
                target_scope=SearchScope(mode="exact", path="project.allowed"),
            ),
        )

    assert await _engram_count(postgres_store, tenant_id=tenant_id) == 0
    child = await _source_fixture(postgres_store, tenant_id=tenant_id, scope_path="project.allowed.child")
    accepted = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project-a"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project-a",
        command=_command(
            child.cell_id,
            markdown="# Narrow child",
            target_scope=SearchScope(mode="descendants", path="project.allowed", max_depth=1),
        ),
    )

    assert accepted.provenance.scope == SearchScope(mode="exact", path="project.allowed.child")
    assert await _engram_count(postgres_store, tenant_id=tenant_id) == 1


@pytest.mark.asyncio
async def test_live_postgres_reverse_lookup_orders_truncates_and_rejects_limits(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-lookup-order-{uuid4().hex}"
    fixture = await _source_fixture(postgres_store, tenant_id=tenant_id)
    created: list[EngramRecord] = []
    for index in range(3):
        created.append(
            await postgres_store.propose_engram(
                subject=_subject(tenant_id, "operator", "project-order"),
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project-order",
                proposal=_proposal(fixture.cell_id, markdown=f"# Lookup {index}"),
            )
        )
    lookup = _lookup(fixture, project_id="project-order")
    expected = tuple(
        sorted(
            (EngramDependencyTarget(engram_id=item.engram_id, revision=item.revision) for item in created),
            key=lambda item: (str(item.engram_id), item.revision),
        )
    )
    assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=lookup) == expected
    assert await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=lookup, limit=2) == expected[:2]
    for limit in (0, -1, 101):
        with pytest.raises(BrainValidationError, match="limit is invalid"):
            await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=lookup, limit=limit)


@pytest.mark.asyncio
async def test_live_postgres_reverse_lookup_fails_closed_for_malformed_persisted_target(
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = f"engram-lookup-malformed-{uuid4().hex}"
    fixture = await _source_fixture(postgres_store, tenant_id=tenant_id)
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        _ = await connection.execute(
            """CREATE TEMPORARY TABLE engram_dependencies (
                engram_id TEXT NOT NULL, revision INTEGER NOT NULL, tenant_id TEXT NOT NULL,
                project_id TEXT NOT NULL, dependency_kind TEXT NOT NULL, dependency_id TEXT NOT NULL,
                source_id TEXT, source_revision_id TEXT, source_content_hash TEXT,
                source_manifest_hash TEXT, edge_revision_id TEXT, content_hash TEXT,
                source_cell_id TEXT, target_cell_id TEXT
            ) ON COMMIT PRESERVE ROWS"""
        )
        _ = await connection.execute(
            """INSERT INTO engram_dependencies (
                engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id, source_id,
                source_revision_id, source_content_hash, source_manifest_hash
            ) VALUES ('not-a-uuid', 1, %(tenant_id)s, 'project-a', 'brain_cell', %(dependency_id)s,
                      %(source_id)s, %(source_revision_id)s, %(source_content_hash)s,
                      %(source_manifest_hash)s)""",
            {
                "tenant_id": tenant_id,
                "dependency_id": str(fixture.cell_id),
                "source_id": str(fixture.source_id),
                "source_revision_id": str(fixture.source_revision_id),
                "source_content_hash": fixture.content_hash,
                "source_manifest_hash": fixture.manifest_hash,
            },
        )

        @asynccontextmanager
        async def same_connection() -> AsyncGenerator[PgConnection]:
            yield connection

        async def tenant_connection(_: str) -> object:
            return same_connection()

        monkeypatch.setattr(postgres_store, "tenant_connection", tenant_connection)
        with pytest.raises(BrainValidationError, match="persisted Engram dependency lookup is invalid"):
            await postgres_store.find_engram_dependents(tenant_id=tenant_id, lookup=_lookup(fixture))
