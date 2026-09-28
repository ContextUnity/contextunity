"""PostgreSQL RLS-backed persistence for Engram source grants."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from contextunity.core.cell_edges import CellRelation
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_sources import (
    EngramSelectedCell,
    EngramSelectedEdge,
    EngramSourceGrantReceipt,
    EngramSourcePinReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
    TenantEngramAuthorityReceipt,
)
from contextunity.core.types import is_object_dict, is_object_list
from psycopg.types.json import Jsonb

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.currentness import cell_currentness_sql

from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all_normalized


class PostgresEngramSourceGrantsMixin(PostgresStoreBase):
    """Own short tenant-scoped CAS transactions for source grant authority."""

    async def check_engram_source_eligibility(
        self,
        *,
        audience: ProjectEngramAudience | TenantEngramAudience,
        producer_project_id: str,
    ) -> bool:
        """Report whether this producer has a currently usable source grant."""
        audience_id = audience.project_id if audience.kind == "project" else audience.tenant_id
        if audience.kind == "project" and audience.project_id != producer_project_id:
            return False

        async with await self.tenant_connection(audience.tenant_id) as conn:
            authority_revision: int | None = None
            if audience.kind == "tenant":
                authority = await fetch_all_normalized(
                    conn,
                    """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
                       WHERE tenant_id = %(tenant_id)s FOR SHARE""",
                    {"tenant_id": audience.tenant_id},
                )
                if (
                    len(authority) != 1
                    or authority[0].get("state") != "active"
                    or authority[0].get("publisher_project_id") != producer_project_id
                ):
                    return False
                try:
                    authority_revision = _positive_int(
                        authority[0].get("revision"), "tenant authority revision"
                    )
                except BrainValidationError:
                    return False

            grants = await fetch_all_normalized(
                conn,
                """SELECT source_kind, source_id::text AS source_id,
                          source_revision_id::text AS source_revision_id,
                          source_hash, source_pins_json
                   FROM engram_source_grants
                   WHERE tenant_id = %(tenant_id)s AND audience_kind = %(audience_kind)s
                     AND audience_id = %(audience_id)s AND state = 'active'
                     AND tenant_authority_revision IS NOT DISTINCT FROM %(authority_revision)s
                   ORDER BY source_kind, source_id, source_revision_id FOR SHARE""",
                {
                    "tenant_id": audience.tenant_id,
                    "audience_kind": audience.kind,
                    "audience_id": audience_id,
                    "authority_revision": authority_revision,
                },
            )
            for grant in grants:
                try:
                    source_hash, pins = await self._source_receipt(
                        conn,
                        tenant_id=audience.tenant_id,
                        source_kind=_text(grant.get("source_kind"), "grant source kind"),
                        source_id=_text(grant.get("source_id"), "grant source id"),
                        source_revision_id=_text(
                            grant.get("source_revision_id"), "grant source revision"
                        ),
                    )
                    stored_hash = _text(grant.get("source_hash"), "source grant hash")
                    stored_pins = _stored_pins(grant.get("source_pins_json"))
                except BrainValidationError:
                    continue
                if source_hash == stored_hash and pins == stored_pins:
                    return True
        return False

    async def select_engram_sources(
        self, *, request: SelectEngramSourcesRequest, producer_project_id: str
    ) -> SelectEngramSourcesReceipt:
        """Select current tenant-visible sources with a total reference bound."""
        audience = request.audience
        audience_id = audience.project_id if audience.kind == "project" else audience.tenant_id
        if audience.kind == "project" and audience_id != producer_project_id:
            raise BrainValidationError(
                "Project Engram selection requires the exact producer binding"
            )
        authority_revision: int | None = None
        async with await self.tenant_connection(audience.tenant_id) as conn:
            if audience.kind == "tenant":
                authority = await fetch_all_normalized(
                    conn,
                    """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
                       WHERE tenant_id = %(tenant_id)s FOR SHARE""",
                    {"tenant_id": audience.tenant_id},
                )
                if (
                    len(authority) != 1
                    or authority[0].get("state") != "active"
                    or authority[0].get("publisher_project_id") != producer_project_id
                ):
                    raise BrainValidationError(
                        "Tenant Engram publisher authority is not active for this service"
                    )
                authority_revision = _positive_int(
                    authority[0].get("revision"), "tenant authority revision"
                )

            cell_rows = await fetch_all_normalized(
                conn,
                f"""SELECT source_grant.grant_id::text AS grant_id,
                          source_grant.current_revision AS grant_revision,
                          source_grant.tenant_authority_revision, source.source_id::text AS source_id,
                          revision.revision_id::text AS source_revision_id, revision.accepted_at,
                          revision.manifest_hash, manifest.record_key, cell.id::text AS cell_id,
                          cell.content, cell.content_hash
                   FROM engram_source_grants AS source_grant
                   JOIN cell_sources AS source ON source.tenant_id = source_grant.tenant_id
                     AND source.source_id = source_grant.source_id::text
                   JOIN cell_source_revisions AS revision ON revision.tenant_id = source.tenant_id
                     AND revision.source_id = source.source_id
                     AND revision.revision_id = source.current_revision_id
                   JOIN cell_source_revision_cells AS manifest ON manifest.tenant_id = revision.tenant_id
                     AND manifest.source_id = revision.source_id
                     AND manifest.revision_id = revision.revision_id
                   JOIN cells AS cell ON cell.tenant_id = manifest.tenant_id
                     AND cell.id = manifest.cell_id AND cell.source_id = manifest.source_id
                     AND cell.source_revision_id = manifest.revision_id
                     AND cell.source_record_key = manifest.record_key
                     AND cell.content_hash = manifest.content_hash
                   WHERE source_grant.tenant_id = %(tenant_id)s AND source_grant.audience_kind = %(audience_kind)s
                     AND source_grant.audience_id = %(audience_id)s AND source_grant.source_kind = 'cell_source'
                     AND source_grant.state = 'active'
                     AND source_grant.tenant_authority_revision IS NOT DISTINCT FROM %(authority_revision)s
                     AND source.state = 'active' AND source.visibility = 'tenant' AND source.user_id IS NULL
                     AND cell.visibility = 'tenant' AND cell.user_id IS NULL
                     AND source.current_revision_id = source_grant.source_revision_id
                     AND revision.result_state = 'active'
                     AND revision.accepted_at >= %(accepted_at_start)s
                     AND revision.accepted_at < %(accepted_at_end)s
                     AND {cell_currentness_sql("cell")}
                   ORDER BY revision.accepted_at, source.source_id, manifest.record_key, cell.id
                   LIMIT %(limit)s
                   FOR SHARE OF source_grant, source, cell""",
                {
                    "tenant_id": audience.tenant_id,
                    "audience_kind": audience.kind,
                    "audience_id": audience_id,
                    "authority_revision": authority_revision,
                    "accepted_at_start": request.accepted_at_start,
                    "accepted_at_end": request.accepted_at_end,
                    "limit": request.max_source_refs,
                },
            )
            cells = tuple(
                EngramSelectedCell(
                    source_id=_text(row.get("source_id"), "selected source id"),
                    source_revision_id=_text(
                        row.get("source_revision_id"), "selected source revision"
                    ),
                    accepted_at=_utc_datetime(row.get("accepted_at"), "source accepted_at"),
                    manifest_hash=_text(row.get("manifest_hash"), "source manifest hash"),
                    grant_id=_text(row.get("grant_id"), "source grant id"),
                    grant_revision=_positive_int(
                        row.get("grant_revision"), "source grant revision"
                    ),
                    tenant_authority_revision=(
                        _optional_positive_int(
                            row.get("tenant_authority_revision"), "tenant authority revision"
                        )
                    ),
                    cell_id=_text(row.get("cell_id"), "selected cell id"),
                    record_key=_text(row.get("record_key"), "selected record key"),
                    content=_text(row.get("content"), "selected cell content", allow_empty=True),
                    content_hash=_text(row.get("content_hash"), "selected content hash"),
                )
                for row in cell_rows
            )
            selected_cells = {cell.cell_id: cell for cell in cells}
            remaining_refs = request.max_source_refs - len(cells)
            edge_rows: list[dict[str, object]] = []
            if remaining_refs > 0:
                edge_rows = await fetch_all_normalized(
                    conn,
                    f"""SELECT source_grant.grant_id::text AS grant_id,
                              source_grant.current_revision AS grant_revision,
                              source_grant.tenant_authority_revision, revision.edge_id::text AS edge_id,
                              revision.revision_id::text AS revision_id, revision.created_at,
                              revision.content_hash, revision.source_cell_id, revision.target_cell_id,
                              revision.relation, revision.weight
                       FROM engram_source_grants AS source_grant
                       JOIN cell_edges AS edge ON edge.tenant_id = source_grant.tenant_id
                         AND edge.edge_id = source_grant.source_id
                       JOIN cell_edge_revisions AS revision ON revision.tenant_id = edge.tenant_id
                         AND revision.edge_id = edge.edge_id
                         AND revision.revision_id = edge.current_revision_id
                       JOIN cells AS source_cell ON source_cell.tenant_id = revision.tenant_id
                         AND source_cell.id::text = revision.source_cell_id
                       JOIN cells AS target_cell ON target_cell.tenant_id = revision.tenant_id
                         AND target_cell.id::text = revision.target_cell_id
                       JOIN cell_sources AS source_cell_source
                         ON source_cell_source.tenant_id = source_cell.tenant_id
                         AND source_cell_source.source_id = source_cell.source_id
                       JOIN cell_sources AS target_cell_source
                         ON target_cell_source.tenant_id = target_cell.tenant_id
                         AND target_cell_source.source_id = target_cell.source_id
                       WHERE source_grant.tenant_id = %(tenant_id)s
                         AND source_grant.audience_kind = %(audience_kind)s
                         AND source_grant.audience_id = %(audience_id)s
                         AND source_grant.source_kind = 'cell_edge_revision' AND source_grant.state = 'active'
                         AND source_grant.tenant_authority_revision IS NOT DISTINCT FROM %(authority_revision)s
                         AND edge.current_revision_id = source_grant.source_revision_id
                         AND source_cell.visibility = 'tenant' AND source_cell.user_id IS NULL
                         AND target_cell.visibility = 'tenant' AND target_cell.user_id IS NULL
                         AND source_cell_source.state = 'active'
                         AND source_cell_source.visibility = 'tenant' AND source_cell_source.user_id IS NULL
                         AND source_cell.source_revision_id = source_cell_source.current_revision_id
                         AND target_cell_source.state = 'active'
                         AND target_cell_source.visibility = 'tenant' AND target_cell_source.user_id IS NULL
                         AND target_cell.source_revision_id = target_cell_source.current_revision_id
                         AND revision.created_at >= %(accepted_at_start)s
                         AND revision.created_at < %(accepted_at_end)s
                         AND {cell_currentness_sql("source_cell")}
                         AND {cell_currentness_sql("target_cell")}
                       ORDER BY revision.created_at, revision.edge_id, revision.revision_id
                       LIMIT %(limit)s
                       FOR SHARE OF source_grant, edge, source_cell, target_cell,
                           source_cell_source, target_cell_source""",
                    {
                        "tenant_id": audience.tenant_id,
                        "audience_kind": audience.kind,
                        "audience_id": audience_id,
                        "authority_revision": authority_revision,
                        "accepted_at_start": request.accepted_at_start,
                        "accepted_at_end": request.accepted_at_end,
                        "limit": remaining_refs,
                    },
                )
            edges: list[EngramSelectedEdge] = []
            for row in edge_rows:
                source_cell_id = _text(row.get("source_cell_id"), "edge source cell")
                target_cell_id = _text(row.get("target_cell_id"), "edge target cell")
                source_cell = selected_cells.get(source_cell_id)
                target_cell = selected_cells.get(target_cell_id)
                if source_cell is None or target_cell is None:
                    continue
                weight = row.get("weight")
                if not isinstance(weight, int | float):
                    raise BrainValidationError("persisted CellEdge weight is invalid")
                edges.append(
                    EngramSelectedEdge(
                        edge_id=_text(row.get("edge_id"), "selected edge id"),
                        revision_id=_text(row.get("revision_id"), "selected edge revision"),
                        created_at=_utc_datetime(row.get("created_at"), "edge created_at"),
                        content_hash=_text(row.get("content_hash"), "edge content hash"),
                        source_cell_id=source_cell_id,
                        target_cell_id=target_cell_id,
                        relation=CellRelation(_text(row.get("relation"), "edge relation")),
                        weight=float(weight),
                        grant_id=_text(row.get("grant_id"), "edge grant id"),
                        grant_revision=_positive_int(
                            row.get("grant_revision"), "edge grant revision"
                        ),
                        tenant_authority_revision=_optional_positive_int(
                            row.get("tenant_authority_revision"), "tenant authority revision"
                        ),
                        endpoint_pins=(
                            _selected_cell_pin(source_cell, endpoint_role="source"),
                            _selected_cell_pin(target_cell, endpoint_role="target"),
                        ),
                    )
                )
        return SelectEngramSourcesReceipt(
            audience=audience,
            accepted_at_start=request.accepted_at_start,
            accepted_at_end=request.accepted_at_end,
            tenant_authority_revision=authority_revision,
            cells=cells,
            edges=tuple(edges),
        )

    async def set_tenant_engram_authority(
        self,
        *,
        command: SetTenantEngramAuthorityInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> TenantEngramAuthorityReceipt:
        """Set one tenant publisher under the transaction's RLS fence."""
        now = _utc_now()
        async with await self.tenant_connection(command.tenant_id, actor_user_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                "SELECT revision FROM tenant_engram_authority WHERE tenant_id = %(tenant_id)s FOR UPDATE",
                {"tenant_id": command.tenant_id},
            )
            current = (
                0 if not rows else _positive_int(rows[0].get("revision"), "authority revision")
            )
            if current != command.expected_revision:
                raise BrainValidationError("tenant Engram authority revision conflict")
            revision = current + 1
            result = await conn.execute(
                """INSERT INTO tenant_engram_authority (
                    tenant_id, publisher_project_id, revision, state, updated_by_user_id,
                    updated_by_project_id, updated_at
                ) VALUES (%(tenant_id)s, %(publisher_project_id)s, %(revision)s, 'active',
                          %(actor_user_id)s, %(actor_project_id)s, now())
                ON CONFLICT (tenant_id) DO UPDATE SET
                    publisher_project_id = EXCLUDED.publisher_project_id,
                    revision = EXCLUDED.revision, state = EXCLUDED.state,
                    updated_by_user_id = EXCLUDED.updated_by_user_id,
                    updated_by_project_id = EXCLUDED.updated_by_project_id,
                    updated_at = EXCLUDED.updated_at
                WHERE tenant_engram_authority.revision = %(expected_revision)s""",
                {
                    "tenant_id": command.tenant_id,
                    "publisher_project_id": command.publisher_project_id,
                    "revision": revision,
                    "actor_user_id": actor_user_id,
                    "actor_project_id": actor_project_id,
                    "expected_revision": command.expected_revision,
                },
            )
            if result.rowcount != 1:
                raise BrainValidationError("tenant Engram authority revision conflict")
        return TenantEngramAuthorityReceipt(
            tenant_id=command.tenant_id,
            publisher_project_id=command.publisher_project_id,
            revision=revision,
            state="active",
            updated_by_user_id=actor_user_id,
            updated_by_project_id=actor_project_id,
            updated_at=now,
        )

    async def grant_engram_source(
        self,
        *,
        command: GrantEngramSourceInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> EngramSourceGrantReceipt:
        """Create or reactivate an exact source grant through a tenant CAS."""
        return await self._mutate_source_grant(
            command=command,
            actor_user_id=actor_user_id,
            actor_project_id=actor_project_id,
            state="active",
        )

    async def revoke_engram_source_grant(
        self,
        *,
        command: RevokeEngramSourceGrantInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> EngramSourceGrantReceipt:
        """Revoke an exact source grant through a tenant CAS."""
        return await self._mutate_source_grant(
            command=command,
            actor_user_id=actor_user_id,
            actor_project_id=actor_project_id,
            state="revoked",
        )

    async def _mutate_source_grant(
        self,
        *,
        command: GrantEngramSourceInput | RevokeEngramSourceGrantInput,
        actor_user_id: str,
        actor_project_id: str,
        state: Literal["active", "revoked"],
    ) -> EngramSourceGrantReceipt:
        now = _utc_now()
        async with await self.tenant_connection(command.tenant_id, actor_user_id) as conn:
            authority_revision = await self._authorize_audience(
                conn,
                tenant_id=command.tenant_id,
                audience_kind=command.audience_kind,
                audience_id=command.audience_id,
                actor_project_id=actor_project_id,
            )
            params = {
                "tenant_id": command.tenant_id,
                "audience_kind": command.audience_kind,
                "audience_id": command.audience_id,
                "source_kind": command.source_kind,
                "source_id": command.source_id,
                "source_revision_id": command.source_revision_id,
            }
            rows = await fetch_all_normalized(
                conn,
                """SELECT grant_id::text AS grant_id, current_revision, source_hash,
                          source_pins_json, tenant_authority_revision
                   FROM engram_source_grants
                   WHERE tenant_id = %(tenant_id)s AND audience_kind = %(audience_kind)s
                     AND audience_id = %(audience_id)s AND source_kind = %(source_kind)s
                     AND source_id::text = %(source_id)s AND source_revision_id::text = %(source_revision_id)s
                   FOR UPDATE""",
                params,
            )
            current = (
                0 if not rows else _positive_int(rows[0].get("current_revision"), "grant revision")
            )
            if current != command.expected_revision:
                raise BrainValidationError("Engram source grant revision conflict")
            if state == "revoked":
                if not rows:
                    raise BrainValidationError("Engram source grant revision conflict")
                source_hash = _text(rows[0].get("source_hash"), "source grant hash")
                pins = _stored_pins(rows[0].get("source_pins_json"))
            else:
                source_hash, pins = await self._source_receipt(
                    conn,
                    tenant_id=command.tenant_id,
                    source_kind=command.source_kind,
                    source_id=command.source_id,
                    source_revision_id=command.source_revision_id,
                )
            grant_id = str(uuid4()) if not rows else _text(rows[0].get("grant_id"), "grant id")
            revision = current + 1
            pins_json = [pin.model_dump(mode="json") for pin in pins]
            result = await conn.execute(
                """INSERT INTO engram_source_grants (
                    tenant_id, audience_kind, audience_id, source_kind, source_id, source_revision_id,
                    grant_id, current_revision, state, source_hash, source_pins_json,
                    tenant_authority_revision, updated_by_user_id, updated_by_project_id, updated_at
                ) VALUES (%(tenant_id)s, %(audience_kind)s, %(audience_id)s, %(source_kind)s,
                    %(source_id)s, %(source_revision_id)s, %(grant_id)s, %(revision)s, %(state)s,
                    %(source_hash)s, %(pins)s, %(authority_revision)s, %(actor_user_id)s,
                    %(actor_project_id)s, now())
                ON CONFLICT (tenant_id, audience_kind, audience_id, source_kind, source_id, source_revision_id)
                DO UPDATE SET current_revision = EXCLUDED.current_revision, state = EXCLUDED.state,
                    source_hash = EXCLUDED.source_hash, source_pins_json = EXCLUDED.source_pins_json,
                    tenant_authority_revision = EXCLUDED.tenant_authority_revision,
                    updated_by_user_id = EXCLUDED.updated_by_user_id,
                    updated_by_project_id = EXCLUDED.updated_by_project_id, updated_at = EXCLUDED.updated_at
                WHERE engram_source_grants.current_revision = %(expected_revision)s""",
                {
                    **params,
                    "grant_id": grant_id,
                    "revision": revision,
                    "state": state,
                    "source_hash": source_hash,
                    "pins": Jsonb(pins_json),
                    "authority_revision": authority_revision,
                    "actor_user_id": actor_user_id,
                    "actor_project_id": actor_project_id,
                    "expected_revision": command.expected_revision,
                },
            )
            if result.rowcount != 1:
                raise BrainValidationError("Engram source grant revision conflict")
            await conn.execute(
                """INSERT INTO engram_source_grant_revisions (
                    tenant_id, grant_id, revision, state, source_hash, source_pins_json,
                    tenant_authority_revision, updated_by_user_id, updated_by_project_id, updated_at
                ) VALUES (%(tenant_id)s, %(grant_id)s, %(revision)s, %(state)s, %(source_hash)s,
                    %(pins)s, %(authority_revision)s, %(actor_user_id)s, %(actor_project_id)s, now())""",
                {
                    "tenant_id": command.tenant_id,
                    "grant_id": grant_id,
                    "revision": revision,
                    "state": state,
                    "source_hash": source_hash,
                    "pins": Jsonb(pins_json),
                    "authority_revision": authority_revision,
                    "actor_user_id": actor_user_id,
                    "actor_project_id": actor_project_id,
                },
            )
        return EngramSourceGrantReceipt(
            tenant_id=command.tenant_id,
            audience_kind=command.audience_kind,
            audience_id=command.audience_id,
            source_kind=command.source_kind,
            source_id=command.source_id,
            source_revision_id=command.source_revision_id,
            source_hash=source_hash,
            grant_id=grant_id,
            current_revision=revision,
            state=state,
            tenant_authority_revision=authority_revision,
            source_pins=tuple(pins),
            updated_by_user_id=actor_user_id,
            updated_by_project_id=actor_project_id,
            updated_at=now,
        )

    @staticmethod
    async def _authorize_audience(
        conn: PgConnection,
        *,
        tenant_id: str,
        audience_kind: str,
        audience_id: str,
        actor_project_id: str,
    ) -> int | None:
        if audience_kind == "project":
            if audience_id != actor_project_id:
                raise BrainValidationError(
                    "Project source grants require the exact project binding"
                )
            return None
        rows = await fetch_all_normalized(
            conn,
            """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
               WHERE tenant_id = %(tenant_id)s FOR SHARE""",
            {"tenant_id": tenant_id},
        )
        if (
            len(rows) != 1
            or rows[0].get("state") != "active"
            or rows[0].get("publisher_project_id") != actor_project_id
        ):
            raise BrainValidationError("tenant Engram source grants require the current publisher")
        return _positive_int(rows[0].get("revision"), "tenant authority revision")

    async def _source_receipt(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        source_kind: str,
        source_id: str,
        source_revision_id: str,
    ) -> tuple[str, tuple[EngramSourcePinReceipt, ...]]:
        if source_kind == "cell_source":
            pins = await self._source_pins(
                conn,
                tenant_id=tenant_id,
                source_id=source_id,
                source_revision_id=source_revision_id,
            )
        else:
            rows = await fetch_all_normalized(
                conn,
                """SELECT revision.source_cell_id::text AS source_cell_id,
                          revision.target_cell_id::text AS target_cell_id
                   FROM cell_edges AS edge JOIN cell_edge_revisions AS revision
                     ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id
                   WHERE edge.tenant_id = %(tenant_id)s AND edge.edge_id::text = %(edge_id)s
                     AND edge.current_revision_id::text = %(revision_id)s
                     AND revision.revision_id::text = %(revision_id)s FOR SHARE OF edge""",
                {"tenant_id": tenant_id, "edge_id": source_id, "revision_id": source_revision_id},
            )
            if len(rows) != 1:
                raise BrainValidationError(
                    "Engram CellEdge grant requires an exact current revision"
                )
            pins = (
                await self._cell_pin(
                    conn,
                    tenant_id=tenant_id,
                    cell_id=_text(rows[0].get("source_cell_id"), "source cell"),
                    endpoint_role="source",
                ),
                await self._cell_pin(
                    conn,
                    tenant_id=tenant_id,
                    cell_id=_text(rows[0].get("target_cell_id"), "target cell"),
                    endpoint_role="target",
                ),
            )
        encoded = json.dumps(
            [pin.model_dump(mode="json") for pin in pins], sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), tuple(pins)

    @staticmethod
    async def _source_pins(
        conn: PgConnection, *, tenant_id: str, source_id: str, source_revision_id: str
    ) -> tuple[EngramSourcePinReceipt, ...]:
        rows = await fetch_all_normalized(
            conn,
            """SELECT manifest.record_key, manifest.cell_id::text AS cell_id, manifest.content_hash,
                      revision.manifest_hash
               FROM cell_sources AS source JOIN cell_source_revisions AS revision
                 ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                AND revision.revision_id = source.current_revision_id
               JOIN cell_source_revision_cells AS manifest
                 ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
                AND manifest.revision_id = revision.revision_id
               JOIN cells AS cell
                 ON cell.tenant_id = manifest.tenant_id AND cell.id::text = manifest.cell_id::text
                AND cell.source_id = source.source_id AND cell.source_revision_id = revision.revision_id
                AND cell.source_record_key = manifest.record_key AND cell.content_hash = manifest.content_hash
               WHERE source.tenant_id = %(tenant_id)s AND source.source_id::text = %(source_id)s
                 AND source.current_revision_id::text = %(source_revision_id)s AND source.state = 'active'
                 AND source.visibility = 'tenant' AND source.user_id IS NULL
                 AND revision.result_state = 'active'
                 AND cell.visibility = 'tenant' AND cell.user_id IS NULL
               ORDER BY manifest.record_key FOR SHARE OF source, cell""",
            {
                "tenant_id": tenant_id,
                "source_id": source_id,
                "source_revision_id": source_revision_id,
            },
        )
        if not rows:
            raise BrainValidationError(
                "Engram source grant requires an exact current source revision"
            )
        return tuple(
            EngramSourcePinReceipt(
                source_id=source_id,
                source_revision_id=source_revision_id,
                record_key=_text(row.get("record_key"), "source record key"),
                cell_id=_text(row.get("cell_id"), "source cell"),
                content_hash=_text(row.get("content_hash"), "source content hash"),
                manifest_hash=_text(row.get("manifest_hash"), "source manifest hash"),
            )
            for row in rows
        )

    @staticmethod
    async def _cell_pin(
        conn: PgConnection,
        *,
        tenant_id: str,
        cell_id: str,
        endpoint_role: Literal["source", "target"],
    ) -> EngramSourcePinReceipt:
        rows = await fetch_all_normalized(
            conn,
            """SELECT cell.source_id::text AS source_id, cell.source_revision_id::text AS source_revision_id,
                      cell.source_record_key, cell.id::text AS cell_id, cell.content_hash, revision.manifest_hash
               FROM cells AS cell JOIN cell_sources AS source
                 ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
               JOIN cell_source_revisions AS revision
                 ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                AND revision.revision_id = source.current_revision_id
               JOIN cell_source_revision_cells AS manifest
                 ON manifest.tenant_id = cell.tenant_id AND manifest.source_id = source.source_id
                AND manifest.revision_id = revision.revision_id AND manifest.cell_id = cell.id
                AND manifest.record_key = cell.source_record_key
                AND manifest.content_hash = cell.content_hash
               WHERE cell.tenant_id = %(tenant_id)s AND cell.id::text = %(cell_id)s
                 AND cell.source_revision_id = source.current_revision_id AND source.state = 'active'
                 AND source.visibility = 'tenant' AND source.user_id IS NULL
                 AND revision.result_state = 'active'
                 AND cell.visibility = 'tenant' AND cell.user_id IS NULL
               FOR SHARE OF cell, source""",
            {"tenant_id": tenant_id, "cell_id": cell_id},
        )
        if len(rows) != 1:
            raise BrainValidationError("Engram CellEdge endpoint is not current")
        row = rows[0]
        return EngramSourcePinReceipt(
            endpoint_role=endpoint_role,
            source_id=_text(row.get("source_id"), "endpoint source"),
            source_revision_id=_text(row.get("source_revision_id"), "endpoint source revision"),
            record_key=_text(row.get("source_record_key"), "endpoint record key"),
            cell_id=_text(row.get("cell_id"), "endpoint cell"),
            content_hash=_text(row.get("content_hash"), "endpoint content hash"),
            manifest_hash=_text(row.get("manifest_hash"), "endpoint manifest hash"),
        )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _text(value: object, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value):
        raise BrainValidationError(f"persisted {label} is invalid")
    return value


def _optional_positive_int(value: object, label: str) -> int | None:
    return None if value is None else _positive_int(value, label)


def _stored_pins(value: object) -> tuple[EngramSourcePinReceipt, ...]:
    if not is_object_list(value) or not value or any(not is_object_dict(pin) for pin in value):
        raise BrainValidationError("persisted source grant pins are invalid")
    try:
        return tuple(EngramSourcePinReceipt.model_validate(pin) for pin in value)
    except ValueError as exc:
        raise BrainValidationError("persisted source grant pins are invalid") from exc


def _utc_datetime(value: object, label: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise BrainValidationError(f"persisted {label} is invalid") from exc
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() != UTC.utcoffset(value)
    ):
        raise BrainValidationError(f"persisted {label} is not a UTC timestamp")
    return value.astimezone(UTC)


def _selected_cell_pin(
    cell: EngramSelectedCell, *, endpoint_role: Literal["source", "target"]
) -> EngramSourcePinReceipt:
    return EngramSourcePinReceipt(
        endpoint_role=endpoint_role,
        source_id=cell.source_id,
        source_revision_id=cell.source_revision_id,
        record_key=cell.record_key,
        cell_id=cell.cell_id,
        content_hash=cell.content_hash,
        manifest_hash=cell.manifest_hash,
    )


def _positive_int(value: object, label: str) -> int:
    if not isinstance(value, int) or value < 1:
        raise BrainValidationError(f"persisted {label} is invalid")
    return value


__all__ = ("PostgresEngramSourceGrantsMixin",)
