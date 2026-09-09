"""PostgreSQL immutable-source snapshot and graph-cell persistence."""

from __future__ import annotations

from hashlib import sha256
from typing import Literal, TypeGuard, cast
from uuid import UUID

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from psycopg import AsyncConnection
from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

from contextunity.brain.core.exceptions import (
    BrainGraphError,
    BrainStorageError,
    BrainValidationError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphNode,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)
from contextunity.brain.graph_enrichment._models import (
    DerivedDocumentGraphCellReceipt,
    DerivedDocumentGraphCellReceiptItem,
)

from .base import PostgresStoreBase
from .helpers import Json, fetch_all
from .source_lifecycle_common import ManifestRow, manifest_hash


def _is_postgres_connection(value: object) -> TypeGuard[AsyncConnection[object]]:
    return isinstance(value, AsyncConnection)


def _required_str(value: object, *, field: str) -> str:
    if isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def _optional_str(value: object, *, field: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def _ordinal(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise BrainGraphError(message="Source snapshot has an invalid manifest ordinal")


def _visibility(value: object) -> Literal["user", "tenant"]:
    if value == "user":
        return "user"
    if value == "tenant":
        return "tenant"
    raise BrainGraphError(message="Source snapshot has an invalid visibility")


def _redaction_status(value: object) -> Literal["not_redacted", "redacted"]:
    if value == "not_redacted":
        return "not_redacted"
    if value == "redacted":
        return "redacted"
    raise BrainGraphError(message="Source snapshot has an invalid redaction status")


async def insert_derived_document_graph_cells_in_transaction(
    *,
    transaction: AsyncConnection[object],
    snapshot: ImmutableSourceRevisionSnapshot,
    nodes: tuple[DerivedDocumentGraphNode, ...],
) -> DerivedDocumentGraphCellReceipt:
    """Persist graph-owned Cells and mint an exact receipt from insert results."""
    receipt_items: list[DerivedDocumentGraphCellReceiptItem] = []
    for node in nodes:
        if (
            node.tenant_id != snapshot.tenant_id
            or node.source_id != snapshot.source_id
            or node.source_revision_id != snapshot.source_revision_id
            or node.scope_path != snapshot.scope_path
        ):
            raise BrainValidationError("derived Cell does not match its locked source")
        cursor = await transaction.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, "
            "source_revision_id, source_record_key, source_ref, title, content, struct_data, "
            "scope_path, content_hash, confidence, visibility, updated_at) VALUES "
            "(%(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s, 'document_graph', "
            "%(source_id)s, %(source_revision_id)s, %(source_record_key)s, %(source_ref)s, "
            "%(title)s, %(content)s, %(struct_data)s, %(scope_path)s::ltree, "
            "%(content_hash)s, 1.0, %(visibility)s, now()) "
            "RETURNING id, source_record_key, content_hash",
            {
                "id": str(node.cell_id),
                "tenant_id": node.tenant_id,
                "user_id": snapshot.source_owner_user_id,
                "cell_kind": node.cell_kind,
                "source_id": str(node.source_id),
                "source_revision_id": str(node.source_revision_id),
                "source_record_key": node.record_key,
                "source_ref": str(snapshot.source_revision_id),
                "title": node.title,
                "content": node.content,
                "struct_data": Json(
                    {
                        "source_id": str(node.source_id),
                        "source_revision_id": str(node.source_revision_id),
                        "source_record_key": node.record_key,
                        "source_local_node_key": node.source_local_node_key,
                        "manifest_cell_id": str(node.manifest_cell_id),
                        "title": node.title,
                        "reference_label": node.reference_label,
                        "reference_locator": node.reference_locator,
                        "reference_anchor": node.reference_anchor,
                    }
                ),
                "scope_path": node.scope_path,
                "content_hash": node.content_hash,
                "visibility": node.visibility,
            },
        )
        row = await cursor.fetchone()
        if row is None:
            raise BrainValidationError("derived Cell insertion did not return a receipt")
        receipt_row = cast(tuple[object, object, object], row)
        receipt_items.append(
            DerivedDocumentGraphCellReceiptItem(
                cell_id=UUID(str(receipt_row[0])),
                record_key=str(receipt_row[1]),
                content_hash=str(receipt_row[2]),
            )
        )
    return DerivedDocumentGraphCellReceipt(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        cells=tuple(receipt_items),
    )


class SourceLifecycleSnapshotMixin(PostgresStoreBase):
    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        """Read the exact active head and its immutable manifest projection."""
        try:
            async with await self.tenant_connection(tenant_id) as conn:
                sources = await fetch_all(
                    conn,
                    """
                    SELECT user_id, visibility, redaction_status, scope_path::text AS scope_path, state,
                           current_revision_id, owner_source_type
                    FROM cell_sources
                    WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                    FOR NO KEY UPDATE
                    """,
                    {"tenant_id": tenant_id, "source_id": str(source_id)},
                )
                if not sources:
                    raise BrainGraphError(message="Source snapshot was not found")
                source = sources[0]
                if source["state"] != "active" or str(source["current_revision_id"]) != str(
                    source_revision_id
                ):
                    raise StaleSourceRevisionError()
                revisions = await fetch_all(
                    conn,
                    """
                    SELECT manifest_hash, redaction_status FROM cell_source_revisions
                    WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                      AND revision_id = %(revision_id)s
                    """,
                    {
                        "tenant_id": tenant_id,
                        "source_id": str(source_id),
                        "revision_id": source_revision_id,
                    },
                )
                if not revisions:
                    raise BrainGraphError(message="Source revision snapshot was not found")
                rows = await fetch_all(
                    conn,
                    """
                    SELECT manifest.ordinal, manifest.record_key, manifest.cell_id,
                           manifest.content_hash, manifest.reference_label,
                           manifest.reference_locator, manifest.reference_anchor,
                           manifest.adapter_detail, cells.tenant_id AS cell_tenant_id,
                           cells.user_id AS cell_user_id, cells.source_id AS cell_source_id,
                           cells.source_revision_id AS cell_source_revision_id,
                           cells.source_record_key AS cell_source_record_key,
                           cells.content_hash AS cell_content_hash,
                           cells.scope_path::text AS cell_scope_path,
                            cells.visibility AS cell_visibility, cells.source_type AS cell_source_type,
                            cells.cell_kind, cells.title, cells.content
                    FROM cell_source_revision_cells AS manifest
                    LEFT JOIN cells ON cells.tenant_id = manifest.tenant_id
                     AND cells.id = manifest.cell_id
                    WHERE manifest.tenant_id = %(tenant_id)s
                      AND manifest.source_id = %(source_id)s
                      AND manifest.revision_id = %(revision_id)s
                    ORDER BY manifest.ordinal
                    """,
                    {
                        "tenant_id": tenant_id,
                        "source_id": str(source_id),
                        "revision_id": source_revision_id,
                    },
                )
                if not rows:
                    raise BrainGraphError(
                        message="Source revision snapshot has no immutable members"
                    )
                visibility = _visibility(source["visibility"])
                redaction_status = _redaction_status(source["redaction_status"])
                if _redaction_status(revisions[0]["redaction_status"]) != redaction_status:
                    raise BrainGraphError(message="Source snapshot redaction status is invalid")
                scope_path = _required_str(source["scope_path"], field="scope path")
                owner_user_id = _optional_str(source["user_id"], field="owner")
                cell_visibility = "private" if visibility == "user" else "tenant"
                manifest_rows: list[ManifestRow] = []
                members: list[SnapshotMember] = []
                for row in rows:
                    ordinal = _ordinal(row["ordinal"])
                    record_key = _required_str(row["record_key"], field="record key")
                    cell_id = _required_str(row["cell_id"], field="cell id")
                    manifest_content_hash = _required_str(
                        row["content_hash"], field="manifest content hash"
                    )
                    adapter_detail = row["adapter_detail"]
                    if adapter_detail is not None and not isinstance(adapter_detail, bytes):
                        raise BrainGraphError(
                            message="Source snapshot has invalid manifest adapter detail"
                        )
                    if (
                        _required_str(row["cell_tenant_id"], field="Cell tenant") != tenant_id
                        or _optional_str(row["cell_user_id"], field="Cell owner") != owner_user_id
                        or _required_str(row["cell_source_id"], field="Cell source")
                        != str(source_id)
                        or _required_str(
                            row["cell_source_revision_id"], field="Cell source revision"
                        )
                        != str(source_revision_id)
                        or _required_str(row["cell_source_record_key"], field="Cell record key")
                        != record_key
                        or _required_str(row["cell_content_hash"], field="Cell content hash")
                        != manifest_content_hash
                        or _required_str(row["cell_scope_path"], field="Cell scope path")
                        != scope_path
                        or _required_str(row["cell_visibility"], field="Cell visibility")
                        != cell_visibility
                    ):
                        raise BrainGraphError(message="Source snapshot Cell provenance is invalid")
                    try:
                        manifest_cell_id = UUID(cell_id)
                    except ValueError as exc:
                        raise BrainGraphError(
                            message="Source snapshot has an invalid cell id"
                        ) from exc
                    content = _required_str(row["content"], field="content")
                    cell_source_type = _required_str(
                        row["cell_source_type"], field="Cell source type"
                    )
                    if cell_source_type != _required_str(
                        source["owner_source_type"], field="source owner type"
                    ):
                        raise BrainGraphError(message="Source snapshot Cell provenance is invalid")
                    if (
                        canonical_braincell_content_hash(
                            identity=BrainCellIdentityInput(source_type=cell_source_type),
                            tenant_id=tenant_id,
                            user_id=owner_user_id,
                            cell_kind=_required_str(row["cell_kind"], field="Cell kind"),
                            content=content,
                        )
                        != manifest_content_hash
                    ):
                        raise BrainGraphError(
                            message="Source snapshot Cell content hash is invalid"
                        )
                    manifest_rows.append(
                        (
                            ordinal,
                            record_key,
                            cell_id,
                            manifest_content_hash,
                            _optional_str(row["reference_label"], field="reference label"),
                            _optional_str(row["reference_locator"], field="reference locator"),
                            _optional_str(row["reference_anchor"], field="reference anchor"),
                            adapter_detail,
                        )
                    )
                    members.append(
                        SnapshotMember(
                            ordinal=ordinal,
                            record_key=record_key,
                            content="" if redaction_status == "redacted" else content,
                            content_hash=sha256(
                                ("" if redaction_status == "redacted" else content).encode("utf-8")
                            ).hexdigest(),
                            manifest_cell_id=manifest_cell_id,
                            title=_optional_str(row["title"], field="title"),
                            reference_label=_optional_str(
                                row["reference_label"], field="reference label"
                            ),
                            reference_locator=_optional_str(
                                row["reference_locator"], field="reference locator"
                            ),
                            reference_anchor=_optional_str(
                                row["reference_anchor"], field="reference anchor"
                            ),
                            scope_path=scope_path,
                            source_visibility=visibility,
                        )
                    )
                manifest_digest = _required_str(
                    revisions[0]["manifest_hash"], field="manifest hash"
                )
                if manifest_hash(manifest_rows) != manifest_digest:
                    raise BrainGraphError(message="Source snapshot manifest hash is invalid")
                return ImmutableSourceRevisionSnapshot(
                    tenant_id=tenant_id,
                    source_id=source_id,
                    source_revision_id=source_revision_id,
                    source_owner_user_id=owner_user_id,
                    source_visibility=visibility,
                    redaction_status=redaction_status,
                    scope_path=scope_path,
                    manifest_digest=manifest_digest,
                    members=tuple(members),
                )
        except (PsycopgError, PoolTimeout) as exc:
            raise BrainStorageError("Source snapshot backend is unavailable") from exc

    async def insert_derived_document_graph_cells_in_transaction(
        self,
        *,
        transaction: object,
        snapshot: ImmutableSourceRevisionSnapshot,
        nodes: tuple[DerivedDocumentGraphNode, ...],
    ) -> DerivedDocumentGraphCellReceipt:
        """Persist graph-owned Cells without changing immutable source manifests."""
        if not _is_postgres_connection(transaction):
            raise BrainValidationError("document graph transaction is not a PostgreSQL connection")
        return await insert_derived_document_graph_cells_in_transaction(
            transaction=transaction, snapshot=snapshot, nodes=nodes
        )
