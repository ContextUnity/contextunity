"""Live PostgreSQL proof for durable, parent-pinned Engram Views."""

from __future__ import annotations

from hashlib import sha256
from uuid import uuid4

import pytest
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import EngramViewGeneration
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engram_view import (
    EngramViewEvidenceCell,
    EngramViewEvidenceSection,
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
    EngramViewSection,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.parsing import json_dumps
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound, TokenBuilder
from psycopg import AsyncConnection, errors, sql
from psycopg.types.json import Jsonb

from services.brain.tests.engram_source_purge_support import apply_source, command
from tests.integration.brain.engram_test_support import create_edge
from tests.integration.brain.postgres.support import disposable_postgres_database, migrated_postgres_store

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
        agent_id="engram-view-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-view-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


def _section(index: int, title: str) -> EngramViewSection:
    payload = json_dumps(
        EngramViewEvidenceSection(
            rows=(EngramViewEvidenceCell(cell_id=uuid4(), content_hash=f"{index:064x}", title=title),)
        ).model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )
    return EngramViewSection(
        payload=payload,
        content_hash=sha256(payload.encode()).hexdigest(),
        token_count=len(payload.split()),
        source_rows=1,
    )


def _obsolete_section_digest(view: EngramViewIndex) -> str:
    """Return the legacy aggregate receipt with only one persisted codec changed."""
    payload = as_json_dict(view.model_dump(mode="json", exclude={"content_hash"}))
    sections = as_json_dict_list(payload.get("sections"))
    if not sections:
        raise AssertionError("View fixture must contain one JSON section")
    obsolete = dict(sections[0])
    obsolete["codec"] = "toon"
    payload["sections"] = json_dict_list_as_json([obsolete, *sections[1:]])
    serialized = json_dumps(payload, sort_keys=True, ensure_ascii=False)
    return sha256(serialized.encode()).hexdigest()


def _view(record: EngramRecord, *, titles: tuple[str, ...]) -> EngramViewIndex:
    sections = tuple(_section(index, title) for index, title in enumerate(titles, start=1))
    view = EngramViewIndex.model_validate(
        {
            "engram_id": record.engram_id,
            "revision": record.revision,
            "source_hash": record.source_hash,
            "parent_content_hash": record.content_hash,
            "content_hash": "0" * 64,
            "prompt_cache_metadata": EngramViewPromptCacheMetadata.from_parent(record),
            "lines": (EngramViewLine(line_id="summary", text="Pinned durable View"),),
            "sections": sections,
            "references": (),
            "token_estimate": 2,
            "token_reduction_percent": 0,
            "codec_decision": "json",
            "status": "generated",
            "pin_state": "pin_set",
        }
    )
    return view.model_copy(update={"content_hash": view.canonical_digest()})


def _tampered_view(view: EngramViewIndex, field: str) -> EngramViewIndex:
    replacements: dict[str, object] = {
        "prompt_cache_key": "f" * 64,
        "parent_engram_id": uuid4(),
        "parent_revision": view.revision + 1,
        "parent_source_hash": "f" * 64,
        "parent_cache_key": "f" * 64,
        "parent_scope_hash": "f" * 64,
        "parent_cache_stability": "invalid",
    }
    metadata = view.prompt_cache_metadata.model_copy(update={field: replacements[field]})
    tampered = view.model_copy(update={"prompt_cache_metadata": metadata})
    return tampered.model_copy(update={"content_hash": tampered.canonical_digest()})


async def _read(
    store: PostgresBrainStore, tenant_id: str, parent: EngramRecord, view: EngramViewIndex
) -> EngramViewIndex | None:
    return await store.get_engram_view(
        tenant_id=tenant_id,
        parent=parent,
        engram_id=str(view.engram_id),
        expected_revision=view.revision,
        expected_source_hash=view.source_hash,
        expected_content_hash=view.parent_content_hash,
    )


async def _read_outcome(
    store: PostgresBrainStore, tenant_id: str, view: EngramViewIndex
) -> EngramViewGeneration | None:
    return await store.get_engram_view_generation_outcome(
        tenant_id=tenant_id,
        engram_id=str(view.engram_id),
        expected_revision=view.revision,
        expected_source_hash=view.source_hash,
        expected_content_hash=view.parent_content_hash,
    )


@pytest.mark.asyncio
async def test_postgres_view_durability_pins_sections_rls_and_atomic_replacement(
    brain_test_dsn: str,
) -> None:
    """A unique PostgreSQL 16 database at the current Brain head preserves valid Views."""
    database = f"engram_view_{uuid4().hex}"
    admin_dsn = f"{brain_test_dsn.rsplit('/', 1)[0]}/postgres"
    async with disposable_postgres_database(admin_dsn, database) as database_dsn:
        async with migrated_postgres_store(database_dsn, "brain", pool_min_size=1, pool_max_size=2) as store:
            async with await AsyncConnection.connect(database_dsn) as connection:
                version = await connection.execute("SHOW server_version_num")
                version_row = await version.fetchone()
                assert version_row is not None
                assert 160000 <= int(version_row[0]) < 170000
                ledger = await connection.execute("SELECT version_num FROM public.alembic_version")
                assert await ledger.fetchall() == [("0004_consolidation_dispatch_claims",)]
            await _exercise_view_persistence(store, database_dsn)


@pytest.mark.asyncio
async def test_postgres_reads_only_the_exact_current_celledge_revision(
    brain_test_dsn: str,
) -> None:
    """The canonical Edge reader preserves the closed revision/content pin under RLS."""
    database = f"engram_view_edge_{uuid4().hex}"
    admin_dsn = f"{brain_test_dsn.rsplit('/', 1)[0]}/postgres"
    async with disposable_postgres_database(admin_dsn, database) as database_dsn:
        async with migrated_postgres_store(database_dsn, "brain", pool_min_size=1, pool_max_size=2) as store:
            tenant_id = f"view-edge-{uuid4().hex}"
            scope = SearchScope(mode="exact", path="project_a.engrams")
            _, _, source_cell_id = await apply_source(
                store, tenant_id=tenant_id, source_key="edge-source", scope_path="project_a.engrams"
            )
            _, _, target_cell_id = await apply_source(
                store, tenant_id=tenant_id, source_key="edge-target", scope_path="project_a.engrams"
            )
            _, _, foreign_cell_id = await apply_source(
                store, tenant_id=tenant_id, source_key="foreign-edge-target", scope_path="project_b.engrams"
            )
            edge = await create_edge(
                store,
                tenant_id=tenant_id,
                source_cell_id=source_cell_id,
                target_cell_id=target_cell_id,
            )
            foreign_edge = await create_edge(
                store,
                tenant_id=tenant_id,
                source_cell_id=source_cell_id,
                target_cell_id=foreign_cell_id,
            )

            source_cell = await store.get_cell(
                tenant_id=tenant_id,
                cell_id=str(source_cell_id),
                user_id="operator",
                project_id="project-a",
                scope=scope,
            )
            foreign_cell = await store.get_cell(
                tenant_id=tenant_id,
                cell_id=str(foreign_cell_id),
                user_id="operator",
                project_id="project-a",
                scope=scope,
            )
            source = await store.get_cell_edge_revision(
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project-a",
                scope=scope,
                reference=edge.evidence_ref(),
            )
            mismatched = await store.get_cell_edge_revision(
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project-a",
                scope=scope,
                reference=edge.evidence_ref().model_copy(update={"content_hash": "0" * 64}),
            )
            foreign = await store.get_cell_edge_revision(
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project-a",
                scope=scope,
                reference=foreign_edge.evidence_ref(),
            )

    assert source_cell is not None
    assert foreign_cell is None
    assert source is not None
    assert source.revision_id == edge.revision_id
    assert mismatched is None
    assert foreign is None


async def _exercise_view_persistence(postgres_store: PostgresBrainStore, database_dsn: str) -> None:
    """Exercise durable View behavior inside the isolated fresh database."""
    tenant_a = f"view-a-{uuid4().hex}"
    tenant_b = f"view-b-{uuid4().hex}"
    _, _, cell_id = await apply_source(postgres_store, tenant_id=tenant_a, source_key="durable-view")
    record = await postgres_store.curate_engram(
        subject=_subject(tenant_a, "operator", "project"),
        tenant_id=tenant_a,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_id),
    )
    original = _view(record, titles=("First", "Second"))
    replacement = _view(record, titles=("Replacement",))
    outcome = EngramViewGeneration(
        view=None,
        engram_id=record.engram_id,
        revision=record.revision,
        source_hash=record.source_hash,
        parent_content_hash=record.content_hash,
        status="generated",
        pin_state="pin_set",
    )
    await postgres_store.put_engram_view(tenant_id=tenant_a, parent=record, view=original)
    await postgres_store.put_engram_view_generation_outcome(tenant_id=tenant_a, outcome=outcome)

    independent_store = PostgresBrainStore(
        dsn=database_dsn, schema=postgres_store.schema, pool_min_size=1, pool_max_size=1
    )
    try:
        restored = await _read(independent_store, tenant_a, record, original)
        assert restored == original
        assert restored is not None
        assert restored.prompt_cache_metadata == original.prompt_cache_metadata
        assert await _read_outcome(independent_store, tenant_a, original) == outcome
    finally:
        await independent_store.close()

    assert await _read(postgres_store, tenant_b, record, original) is None
    assert await _read_outcome(postgres_store, tenant_b, original) is None
    for field in (
        "prompt_cache_key",
        "parent_engram_id",
        "parent_revision",
        "parent_source_hash",
        "parent_cache_key",
        "parent_scope_hash",
        "parent_cache_stability",
    ):
        tampered = _tampered_view(original, field)
        with pytest.raises(ValueError, match="prompt cache metadata"):
            await postgres_store.put_engram_view(tenant_id=tenant_a, parent=record, view=tampered)
        async with await AsyncConnection.connect(database_dsn) as connection:
            await connection.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema))
            )
            await connection.execute(
                "UPDATE engram_view_indexes SET prompt_cache_metadata_json = %s, content_hash = %s "
                "WHERE tenant_id = %s",
                (Jsonb(tampered.prompt_cache_metadata.model_dump(mode="json")), tampered.content_hash, tenant_a),
            )
            await connection.commit()
        assert await _read(postgres_store, tenant_a, record, original) is None
        await postgres_store.put_engram_view(tenant_id=tenant_a, parent=record, view=original)
    for revision, source_hash, content_hash in (
        (original.revision + 1, original.source_hash, original.parent_content_hash),
        (original.revision, "f" * 64, original.parent_content_hash),
        (original.revision, original.source_hash, "0" * 64),
    ):
        assert (
            await postgres_store.get_engram_view(
                tenant_id=tenant_a,
                parent=record,
                engram_id=str(original.engram_id),
                expected_revision=revision,
                expected_source_hash=source_hash,
                expected_content_hash=content_hash,
            )
            is None
        )

    async with await AsyncConnection.connect(database_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        await connection.execute("SET LOCAL ROLE brain_app")
        await connection.execute("SELECT set_config('app.current_tenant', %s, true)", (tenant_b,))
        invisible = await connection.execute("SELECT COUNT(*) FROM engram_view_indexes")
        assert await invisible.fetchone() == (0,)
        update = await connection.execute("UPDATE engram_view_indexes SET content_hash = content_hash")
        assert update.rowcount == 0
        await connection.execute("SAVEPOINT rejected_cross_tenant_section")
        with pytest.raises(errors.InsufficientPrivilege, match="row-level security"):
            await connection.execute(
                """INSERT INTO engram_view_sections (
                    tenant_id, engram_id, revision, ordinal, codec, payload, content_hash, token_count, source_rows
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    tenant_a,
                    original.engram_id,
                    original.revision,
                    2,
                    original.sections[0].codec,
                    original.sections[0].payload,
                    original.sections[0].content_hash,
                    original.sections[0].token_count,
                    original.sections[0].source_rows,
                ),
            )
        await connection.execute("ROLLBACK TO SAVEPOINT rejected_cross_tenant_section")

    async with await AsyncConnection.connect(database_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        await connection.execute(
            """CREATE FUNCTION reject_second_view_section() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.ordinal = 1 THEN RAISE EXCEPTION 'replacement section rejected'; END IF; RETURN NEW; END
            $$"""
        )
        await connection.execute(
            """CREATE TRIGGER reject_second_view_section BEFORE INSERT ON engram_view_sections
                FOR EACH ROW EXECUTE FUNCTION reject_second_view_section()"""
        )
        await connection.commit()
    with pytest.raises(errors.RaiseException, match="replacement section rejected"):
        await postgres_store.put_engram_view(tenant_id=tenant_a, parent=record, view=original)
    assert await _read(postgres_store, tenant_a, record, original) == original

    async with await AsyncConnection.connect(database_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        await connection.execute("DROP TRIGGER reject_second_view_section ON engram_view_sections")
        await connection.execute("DROP FUNCTION reject_second_view_section()")
        await connection.execute(
            "UPDATE engram_view_sections SET content_hash = %s WHERE tenant_id = %s AND ordinal = 0",
            ("0" * 64, tenant_a),
        )
        await connection.commit()
    assert await _read(postgres_store, tenant_a, record, original) is None

    await postgres_store.put_engram_view(tenant_id=tenant_a, parent=record, view=replacement)
    restored = await _read(postgres_store, tenant_a, record, replacement)
    assert restored == replacement
    assert restored is not None
    assert tuple(section.payload for section in restored.sections) == tuple(
        section.payload for section in replacement.sections
    )
    async with await AsyncConnection.connect(database_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        canonical_before = await connection.execute(
            "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = %s AND engram_id = %s AND revision = %s",
            (tenant_a, record.engram_id, record.revision),
        )
        canonical_before_row = await canonical_before.fetchone()
        await connection.execute(
            "UPDATE engram_view_indexes SET content_hash = %s WHERE tenant_id = %s AND engram_id = %s",
            (_obsolete_section_digest(replacement), tenant_a, record.engram_id),
        )
        await connection.execute(
            "UPDATE engram_view_sections SET codec = 'toon' WHERE tenant_id = %s AND engram_id = %s",
            (tenant_a, record.engram_id),
        )
        await connection.commit()
    assert await _read(postgres_store, tenant_a, record, replacement) is None
    async with await AsyncConnection.connect(database_dsn) as connection:
        await connection.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(postgres_store.schema)))
        canonical_after = await connection.execute(
            "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = %s AND engram_id = %s AND revision = %s",
            (tenant_a, record.engram_id, record.revision),
        )
        canonical_after_row = await canonical_after.fetchone()
        stale_codec = await connection.execute(
            "SELECT codec FROM engram_view_sections WHERE tenant_id = %s AND engram_id = %s",
            (tenant_a, record.engram_id),
        )
    assert canonical_before_row == canonical_after_row
    stale_codec_row = await stale_codec.fetchone()
    assert stale_codec_row is not None
    assert stale_codec_row[0] == "toon"
