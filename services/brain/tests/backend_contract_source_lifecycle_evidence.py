"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import UUID

from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _revision_adapter_evidence(
    store: BrainStorageProtocol,
    *,
    revision_id: UUID,
) -> tuple[str, str, str]:
    """Read the server-resolved evidence plus prove no public detail reached the manifest."""
    if isinstance(store, SqliteBrainStore):
        with store.get_sqlite_connection() as connection:
            revision = connection.execute(
                "SELECT resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest "
                "FROM cell_source_revisions WHERE revision_id = ?",
                (str(revision_id),),
            ).fetchone()
            details = connection.execute(
                "SELECT adapter_detail FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(revision_id),),
            ).fetchall()
        if revision is None:
            raise AssertionError("Source revision was not persisted")
        name, version, digest = tuple(revision)
        if (
            not isinstance(name, str)
            or not isinstance(version, str)
            or not isinstance(digest, str)
            or any(detail[0] is not None for detail in details)
        ):
            raise AssertionError("Source revision did not preserve trusted adapter evidence")
        return name, version, digest

    if isinstance(store, PostgresBrainStore):
        async with await store.tenant_connection("_doc") as connection:
            revisions = await fetch_all(
                connection,
                """
                SELECT resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions
                WHERE revision_id = %(revision_id)s
                """,
                {"revision_id": str(revision_id)},
            )
            details = await fetch_all(
                connection,
                """
                SELECT adapter_detail FROM cell_source_revision_cells
                WHERE revision_id = %(revision_id)s
                """,
                {"revision_id": str(revision_id)},
            )
        if len(revisions) != 1:
            raise AssertionError("Source revision was not persisted")
        revision = revisions[0]
        name = revision.get("resolved_adapter_name")
        version = revision.get("resolved_adapter_version")
        digest = revision.get("resolved_adapter_digest")
        if (
            not isinstance(name, str)
            or not isinstance(version, str)
            or not isinstance(digest, str)
            or any(detail.get("adapter_detail") is not None for detail in details)
        ):
            raise AssertionError("Source revision did not preserve trusted adapter evidence")
        return name, version, digest

    raise AssertionError("Unsupported lifecycle storage backend")
