"""Backend contract behavior tests."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceResult,
    CellSourceSubject,
    NormalizationProfile,
)

from contextunity.brain.core.exceptions import BrainGraphError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.schema import build_core_ddl


async def _create_snapshot_tamper_fixture(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> tuple[CellSourceResult, str | None, str, str, str]:
    source_key = f"tamper-source-{uuid4().hex}"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=source_key, source_uri=f"source://{source_key}", kind="knowledge"
            ),
            scope_path="tamper.source",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="durable snapshot tamper proof",
                    title="tamper.txt",
                    payload={"filename": "tamper.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [cell] = await store.query_cells(tenant_id=tenant_id, scope_path="tamper.source")
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            revision = connection.execute(
                "SELECT manifest_hash FROM cell_source_revisions WHERE revision_id = ?",
                (str(created.revision_id),),
            ).fetchone()
            manifest = connection.execute(
                "SELECT reference_label FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(created.revision_id),),
            ).fetchone()
        assert revision is not None and isinstance(revision[0], str)
        assert manifest is not None and (manifest[0] is None or isinstance(manifest[0], str))
        assert isinstance(cell["content"], str)
        assert isinstance(cell["scope_path"], str)
        return created, manifest[0], revision[0], cell["content"], cell["scope_path"]

    assert isinstance(store, PostgresBrainStore)
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT manifest.reference_label, revision.manifest_hash,
                   cells.content, cells.scope_path::text AS scope_path
            FROM cell_source_revision_cells AS manifest
            JOIN cell_source_revisions AS revision ON revision.revision_id = manifest.revision_id
            JOIN cells ON cells.id = manifest.cell_id
            WHERE manifest.tenant_id = %(tenant_id)s
              AND manifest.revision_id = %(revision_id)s
            """,
            {"tenant_id": tenant_id, "revision_id": str(created.revision_id)},
        )
    assert len(rows) == 1
    reference_label = rows[0]["reference_label"]
    manifest_hash = rows[0]["manifest_hash"]
    content = rows[0]["content"]
    scope_path = rows[0]["scope_path"]
    assert reference_label is None or isinstance(reference_label, str)
    assert isinstance(manifest_hash, str)
    assert isinstance(content, str)
    assert isinstance(scope_path, str)
    return created, reference_label, manifest_hash, content, scope_path


def _sqlite_lifecycle_trigger(name: str) -> str:
    statement = next(
        statement
        for statement in build_core_ddl()
        if f"CREATE TRIGGER IF NOT EXISTS {name}" in statement
    )
    return statement


def _apply_sqlite_snapshot_tamper(
    store: SqliteBrainStore,
    *,
    revision_id: UUID,
    cell_id: str,
    tamper: str,
) -> None:
    connection = store.get_sqlite_connection()
    try:
        if tamper == "manifest_reference":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_no_update")
            connection.execute(
                "UPDATE cell_source_revision_cells SET reference_label = ? WHERE revision_id = ?",
                ("tampered-reference", str(revision_id)),
            )
        elif tamper == "manifest_hash":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revisions_no_update")
            connection.execute(
                "UPDATE cell_source_revisions SET manifest_hash = ? WHERE revision_id = ?",
                ("tampered-manifest-hash", str(revision_id)),
            )
        elif tamper == "cell_content":
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET content = ? WHERE id = ?",
                ("tampered durable content", cell_id),
            )
        elif tamper == "cell_provenance":
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET scope_path = ? WHERE id = ?",
                ("tampered.scope", cell_id),
            )
        else:
            raise AssertionError(f"Unknown snapshot tamper: {tamper}")
        connection.commit()
    finally:
        connection.close()


def _restore_sqlite_snapshot_tamper(
    store: SqliteBrainStore,
    *,
    revision_id: UUID,
    cell_id: str,
    reference_label: str | None,
    manifest_hash: str,
    content: str,
    scope_path: str,
    tamper: str,
) -> None:
    connection = store.get_sqlite_connection()
    try:
        if tamper == "manifest_reference":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revision_cells_no_update")
            connection.execute(
                "UPDATE cell_source_revision_cells SET reference_label = ? WHERE revision_id = ?",
                (reference_label, str(revision_id)),
            )
            connection.execute(_sqlite_lifecycle_trigger("cell_source_revision_cells_no_update"))
        elif tamper == "manifest_hash":
            connection.execute("DROP TRIGGER IF EXISTS cell_source_revisions_no_update")
            connection.execute(
                "UPDATE cell_source_revisions SET manifest_hash = ? WHERE revision_id = ?",
                (manifest_hash, str(revision_id)),
            )
            connection.execute(_sqlite_lifecycle_trigger("cell_source_revisions_no_update"))
        elif tamper in {"cell_content", "cell_provenance"}:
            connection.execute("DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard")
            connection.execute(
                "UPDATE cells SET content = ?, scope_path = ? WHERE id = ?",
                (content, scope_path, cell_id),
            )
            connection.execute(_sqlite_lifecycle_trigger("cells_source_managed_immutable_guard"))
        else:
            raise AssertionError(f"Unknown snapshot tamper: {tamper}")
        connection.commit()
        if tamper in {
            "manifest_reference",
            "manifest_hash",
            "cell_content",
            "cell_provenance",
        }:
            trigger_name = (
                "cell_source_revision_cells_no_update"
                if tamper == "manifest_reference"
                else "cell_source_revisions_no_update"
                if tamper == "manifest_hash"
                else "cells_source_managed_immutable_guard"
            )
            assert (
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name = ?",
                    (trigger_name,),
                ).fetchone()[0]
                == trigger_name
            )
    finally:
        connection.close()


async def _postgres_snapshot_mutation(
    *,
    dsn: str,
    schema: str,
    tenant_id: str,
    statement: bytes,
    params: Mapping[str, str | None],
    disable_cell_guard: bool,
) -> None:
    from psycopg import AsyncConnection, sql

    connection = await AsyncConnection.connect(dsn)
    try:
        await connection.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
        )
        await connection.execute(
            "SELECT set_config('app.current_tenant', %(tenant_id)s, true)",
            {"tenant_id": tenant_id},
        )
        await connection.execute("SELECT set_config('app.current_user', '*', true)")
        try:
            if disable_cell_guard:
                await connection.execute(
                    "ALTER TABLE cells DISABLE TRIGGER cells_source_managed_immutable_guard"
                )
            mutation = await connection.execute(statement, params)
            assert mutation.rowcount == 1
            if disable_cell_guard:
                await connection.execute(
                    "ALTER TABLE cells ENABLE TRIGGER cells_source_managed_immutable_guard"
                )
            await connection.commit()
        except BaseException:
            await connection.rollback()
            raise
        if disable_cell_guard:
            trigger = await connection.execute(
                """
                SELECT tgenabled FROM pg_trigger
                WHERE tgname = 'cells_source_managed_immutable_guard'
                """
            )
            assert await trigger.fetchone() == ("O",)
    finally:
        await connection.close()


async def assert_snapshot_tamper_rejected(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    tamper: str,
    postgres_dsn: str | None = None,
) -> None:
    (
        created,
        reference_label,
        manifest_hash,
        content,
        scope_path,
    ) = await _create_snapshot_tamper_fixture(store, tenant_id=tenant_id)
    [cell] = await store.query_cells(tenant_id=tenant_id, scope_path="tamper.source")
    cell_id = str(cell["id"])
    if isinstance(store, SqliteBrainStore):
        try:
            _apply_sqlite_snapshot_tamper(
                store,
                revision_id=created.revision_id,
                cell_id=cell_id,
                tamper=tamper,
            )
            with pytest.raises(BrainGraphError, match=_snapshot_tamper_message(tamper)):
                await store.read_immutable_source_revision(
                    tenant_id=tenant_id,
                    source_id=created.source_id,
                    source_revision_id=created.revision_id,
                )
        finally:
            _restore_sqlite_snapshot_tamper(
                store,
                revision_id=created.revision_id,
                cell_id=cell_id,
                reference_label=reference_label,
                manifest_hash=manifest_hash,
                content=content,
                scope_path=scope_path,
                tamper=tamper,
            )
        return

    assert isinstance(store, PostgresBrainStore)
    assert postgres_dsn is not None
    if tamper == "manifest_reference":
        statement = (
            b"UPDATE cell_source_revision_cells SET reference_label = %(value)s "
            b"WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
        )
        params = {
            "value": "tampered-reference",
            "tenant_id": tenant_id,
            "revision_id": str(created.revision_id),
        }
        disable_cell_guard = False
    elif tamper == "manifest_hash":
        statement = (
            b"UPDATE cell_source_revisions SET manifest_hash = %(value)s "
            b"WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
        )
        params = {
            "value": "tampered-manifest-hash",
            "tenant_id": tenant_id,
            "revision_id": str(created.revision_id),
        }
        disable_cell_guard = False
    elif tamper == "cell_content":
        statement = b"UPDATE cells SET content = %(value)s WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
        params = {"value": "tampered durable content", "tenant_id": tenant_id, "cell_id": cell_id}
        disable_cell_guard = True
    elif tamper == "cell_provenance":
        statement = b"UPDATE cells SET scope_path = %(value)s::ltree WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
        params = {"value": "tampered.scope", "tenant_id": tenant_id, "cell_id": cell_id}
        disable_cell_guard = True
    else:
        raise AssertionError(f"Unknown snapshot tamper: {tamper}")
    await _postgres_snapshot_mutation(
        dsn=postgres_dsn,
        schema=store.schema,
        tenant_id=tenant_id,
        statement=statement,
        params=params,
        disable_cell_guard=disable_cell_guard,
    )
    try:
        with pytest.raises(BrainGraphError, match=_snapshot_tamper_message(tamper)):
            await store.read_immutable_source_revision(
                tenant_id=tenant_id,
                source_id=created.source_id,
                source_revision_id=created.revision_id,
            )
    finally:
        if tamper == "manifest_reference":
            statement = (
                b"UPDATE cell_source_revision_cells SET reference_label = %(value)s "
                b"WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
            )
            params = {
                "value": reference_label,
                "tenant_id": tenant_id,
                "revision_id": str(created.revision_id),
            }
            disable_cell_guard = False
        elif tamper == "manifest_hash":
            statement = (
                b"UPDATE cell_source_revisions SET manifest_hash = %(value)s "
                b"WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s"
            )
            params = {
                "value": manifest_hash,
                "tenant_id": tenant_id,
                "revision_id": str(created.revision_id),
            }
            disable_cell_guard = False
        elif tamper == "cell_content":
            statement = b"UPDATE cells SET content = %(value)s WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
            params = {"value": content, "tenant_id": tenant_id, "cell_id": cell_id}
            disable_cell_guard = True
        else:
            statement = b"UPDATE cells SET scope_path = %(value)s::ltree WHERE tenant_id = %(tenant_id)s AND id = %(cell_id)s"
            params = {"value": scope_path, "tenant_id": tenant_id, "cell_id": cell_id}
            disable_cell_guard = True
        await _postgres_snapshot_mutation(
            dsn=postgres_dsn,
            schema=store.schema,
            tenant_id=tenant_id,
            statement=statement,
            params=params,
            disable_cell_guard=disable_cell_guard,
        )


def _snapshot_tamper_message(tamper: str) -> str:
    if tamper in {"manifest_reference", "manifest_hash"}:
        return r"^Source snapshot manifest hash is invalid$"
    if tamper == "cell_content":
        return r"^Source snapshot Cell content hash is invalid$"
    if tamper == "cell_provenance":
        return r"^Source snapshot Cell provenance is invalid$"
    raise AssertionError(f"Unknown snapshot tamper: {tamper}")
