"""SQLite persistence for explicitly authorized Engram source grants."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_sources import (
    EngramSourceGrantReceipt,
    EngramSourcePinReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SetTenantEngramAuthorityInput,
    TenantEngramAuthorityReceipt,
)
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_list

from contextunity.brain.core.exceptions import BrainValidationError

from .connection import SqliteConnectionMixin


class SqliteEngramSourceGrantsMixin(SqliteConnectionMixin):
    """Own grant and tenant-publisher compare-and-swap state for local Brain."""

    async def check_engram_source_eligibility(
        self,
        *,
        audience: ProjectEngramAudience | TenantEngramAudience,
        producer_project_id: str,
    ) -> bool:
        """Return whether this producer has one currently usable source grant."""
        audience_id = audience.project_id if audience.kind == "project" else audience.tenant_id
        with self._get_connection() as db:
            db.execute("BEGIN")
            authority_revision: int | None = None
            if audience.kind == "project":
                if audience.project_id != producer_project_id:
                    return False
            else:
                authority = db.execute(
                    """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
                       WHERE tenant_id = ?""",
                    (audience.tenant_id,),
                ).fetchone()
                if (
                    authority is None
                    or authority["state"] != "active"
                    or authority["publisher_project_id"] != producer_project_id
                ):
                    return False
                try:
                    authority_revision = _positive_int(authority["revision"], "authority revision")
                except BrainValidationError:
                    return False
            grants = db.execute(
                """SELECT source_kind, source_id, source_revision_id, source_hash,
                          source_pins_json, tenant_authority_revision
                   FROM engram_source_grants
                   WHERE tenant_id = ? AND audience_kind = ? AND audience_id = ? AND state = 'active'
                     AND tenant_authority_revision IS ?""",
                (audience.tenant_id, audience.kind, audience_id, authority_revision),
            ).fetchall()
            for grant in grants:
                try:
                    source_hash, pins = self._source_receipt(
                        db,
                        tenant_id=audience.tenant_id,
                        source_kind=_text(grant["source_kind"], "grant source kind"),
                        source_id=_text(grant["source_id"], "grant source id"),
                        source_revision_id=_text(
                            grant["source_revision_id"], "grant source revision"
                        ),
                    )
                    stored_hash, stored_pins, stored_authority_revision = _persisted_grant_receipt(
                        grant
                    )
                except BrainValidationError:
                    continue
                if (
                    source_hash == stored_hash
                    and pins == stored_pins
                    and stored_authority_revision == authority_revision
                ):
                    return True
        return False

    async def set_tenant_engram_authority(
        self,
        *,
        command: SetTenantEngramAuthorityInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> TenantEngramAuthorityReceipt:
        """Set one tenant publisher through an exact revision compare-and-swap."""
        now = _utc_now()
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT revision FROM tenant_engram_authority WHERE tenant_id = ?",
                (command.tenant_id,),
            ).fetchone()
            current = 0 if row is None else _positive_int(row["revision"], "authority revision")
            if current != command.expected_revision:
                raise BrainValidationError("tenant Engram authority revision conflict")
            revision = current + 1
            db.execute(
                """INSERT INTO tenant_engram_authority (
                    tenant_id, publisher_project_id, revision, state, updated_by_user_id,
                    updated_by_project_id, updated_at
                ) VALUES (?, ?, ?, 'active', ?, ?, ?)
                ON CONFLICT(tenant_id) DO UPDATE SET
                    publisher_project_id = excluded.publisher_project_id,
                    revision = excluded.revision,
                    state = excluded.state,
                    updated_by_user_id = excluded.updated_by_user_id,
                    updated_by_project_id = excluded.updated_by_project_id,
                    updated_at = excluded.updated_at
                """,
                (
                    command.tenant_id,
                    command.publisher_project_id,
                    revision,
                    actor_user_id,
                    actor_project_id,
                    now,
                ),
            )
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
        """Create or reactivate one exact current source grant through CAS."""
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
        """Revoke one exact existing source grant through CAS."""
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
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            authority_revision = self._authorize_audience(
                db,
                tenant_id=command.tenant_id,
                audience_kind=command.audience_kind,
                audience_id=command.audience_id,
                actor_project_id=actor_project_id,
            )
            key = (
                command.tenant_id,
                command.audience_kind,
                command.audience_id,
                command.source_kind,
                command.source_id,
                command.source_revision_id,
            )
            row = db.execute(
                """SELECT grant_id, current_revision, source_hash, source_pins_json,
                          tenant_authority_revision FROM engram_source_grants
                   WHERE tenant_id = ? AND audience_kind = ? AND audience_id = ?
                     AND source_kind = ? AND source_id = ? AND source_revision_id = ?""",
                key,
            ).fetchone()
            current = 0 if row is None else _positive_int(row["current_revision"], "grant revision")
            if current != command.expected_revision:
                raise BrainValidationError("Engram source grant revision conflict")
            if state == "active":
                source_hash, pins = self._source_receipt(
                    db,
                    tenant_id=command.tenant_id,
                    source_kind=command.source_kind,
                    source_id=command.source_id,
                    source_revision_id=command.source_revision_id,
                )
            else:
                if row is None:
                    raise BrainValidationError("Engram source grant revision conflict")
                source_hash, pins, authority_revision = _persisted_grant_receipt(row)
            grant_id = str(uuid4()) if row is None else _text(row["grant_id"], "grant id")
            revision = current + 1
            pins_json = json.dumps(
                [pin.model_dump(mode="json") for pin in pins], separators=(",", ":")
            )
            db.execute(
                """INSERT INTO engram_source_grants (
                    tenant_id, audience_kind, audience_id, source_kind, source_id,
                    source_revision_id, grant_id, current_revision, state, source_hash,
                    source_pins_json, tenant_authority_revision, updated_by_user_id,
                    updated_by_project_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, audience_kind, audience_id, source_kind, source_id, source_revision_id)
                DO UPDATE SET current_revision = excluded.current_revision, state = excluded.state,
                    source_hash = excluded.source_hash, source_pins_json = excluded.source_pins_json,
                    tenant_authority_revision = excluded.tenant_authority_revision,
                    updated_by_user_id = excluded.updated_by_user_id,
                    updated_by_project_id = excluded.updated_by_project_id, updated_at = excluded.updated_at
                """,
                (
                    *key,
                    grant_id,
                    revision,
                    state,
                    source_hash,
                    pins_json,
                    authority_revision,
                    actor_user_id,
                    actor_project_id,
                    now,
                ),
            )
            db.execute(
                """INSERT INTO engram_source_grant_revisions (
                    tenant_id, grant_id, revision, state, source_hash, source_pins_json,
                    tenant_authority_revision, updated_by_user_id, updated_by_project_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    command.tenant_id,
                    grant_id,
                    revision,
                    state,
                    source_hash,
                    pins_json,
                    authority_revision,
                    actor_user_id,
                    actor_project_id,
                    now,
                ),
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
    def _authorize_audience(
        db: sqlite3.Connection,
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
        row = db.execute(
            """SELECT publisher_project_id, revision, state FROM tenant_engram_authority
               WHERE tenant_id = ?""",
            (tenant_id,),
        ).fetchone()
        if (
            row is None
            or row["state"] != "active"
            or row["publisher_project_id"] != actor_project_id
        ):
            raise BrainValidationError("tenant Engram source grants require the current publisher")
        return _positive_int(row["revision"], "tenant authority revision")

    def _source_receipt(
        self,
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        source_kind: str,
        source_id: str,
        source_revision_id: str,
    ) -> tuple[str, tuple[EngramSourcePinReceipt, ...]]:
        if source_kind == "cell_source":
            pins = self._source_pins(
                db, tenant_id=tenant_id, source_id=source_id, source_revision_id=source_revision_id
            )
        else:
            edge = db.execute(
                """SELECT source_cell_id, target_cell_id, content_hash FROM cell_edge_revisions
                   WHERE tenant_id = ? AND edge_id = ? AND revision_id = ?""",
                (tenant_id, source_id, source_revision_id),
            ).fetchone()
            if edge is None:
                raise BrainValidationError(
                    "Engram CellEdge grant requires an exact current revision"
                )
            current = db.execute(
                "SELECT current_revision_id FROM cell_edges WHERE tenant_id = ? AND edge_id = ?",
                (tenant_id, source_id),
            ).fetchone()
            if current is None or current["current_revision_id"] != source_revision_id:
                raise BrainValidationError(
                    "Engram CellEdge grant requires an exact current revision"
                )
            pins = (
                self._cell_pin(
                    db,
                    tenant_id=tenant_id,
                    cell_id=_text(edge["source_cell_id"], "source cell"),
                    endpoint_role="source",
                ),
                self._cell_pin(
                    db,
                    tenant_id=tenant_id,
                    cell_id=_text(edge["target_cell_id"], "target cell"),
                    endpoint_role="target",
                ),
            )
        encoded = json.dumps(
            [pin.model_dump(mode="json") for pin in pins], sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), tuple(pins)

    @staticmethod
    def _source_pins(
        db: sqlite3.Connection, *, tenant_id: str, source_id: str, source_revision_id: str
    ) -> tuple[EngramSourcePinReceipt, ...]:
        rows = db.execute(
            """SELECT manifest.record_key, manifest.cell_id, manifest.content_hash, revision.manifest_hash
               FROM cell_sources AS source
               JOIN cell_source_revisions AS revision
                 ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                AND revision.revision_id = source.current_revision_id
               JOIN cell_source_revision_cells AS manifest
                 ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
                AND manifest.revision_id = revision.revision_id
               JOIN cells AS cell
                 ON cell.tenant_id = manifest.tenant_id AND cell.id = manifest.cell_id
                AND cell.source_id = source.source_id AND cell.source_revision_id = revision.revision_id
                AND cell.source_record_key = manifest.record_key AND cell.content_hash = manifest.content_hash
               WHERE source.tenant_id = ? AND source.source_id = ? AND source.current_revision_id = ?
                 AND source.state = 'active' AND source.visibility = 'tenant' AND source.user_id IS NULL
                 AND cell.visibility = 'tenant' AND cell.user_id IS NULL ORDER BY manifest.record_key""",
            (tenant_id, source_id, source_revision_id),
        ).fetchall()
        if not rows:
            raise BrainValidationError(
                "Engram source grant requires an exact current source revision"
            )
        return tuple(
            EngramSourcePinReceipt(
                source_id=source_id,
                source_revision_id=source_revision_id,
                record_key=_text(row["record_key"], "source record key"),
                cell_id=_text(row["cell_id"], "source cell"),
                content_hash=_text(row["content_hash"], "source content hash"),
                manifest_hash=_text(row["manifest_hash"], "source manifest hash"),
            )
            for row in rows
        )

    @staticmethod
    def _cell_pin(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        cell_id: str,
        endpoint_role: Literal["source", "target"],
    ) -> EngramSourcePinReceipt:
        row = db.execute(
            """SELECT cell.source_id, cell.source_revision_id, cell.source_record_key, cell.id,
                      cell.content_hash, revision.manifest_hash
               FROM cells AS cell JOIN cell_sources AS source
                 ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
               JOIN cell_source_revisions AS revision
                 ON revision.tenant_id = source.tenant_id AND revision.source_id = source.source_id
                AND revision.revision_id = source.current_revision_id
               JOIN cell_source_revision_cells AS manifest
                 ON manifest.tenant_id = cell.tenant_id AND manifest.source_id = source.source_id
                AND manifest.revision_id = source.current_revision_id AND manifest.cell_id = cell.id
                AND manifest.record_key = cell.source_record_key AND manifest.content_hash = cell.content_hash
               WHERE cell.tenant_id = ? AND cell.id = ? AND cell.source_revision_id = source.current_revision_id
                 AND source.state = 'active' AND source.visibility = 'tenant' AND source.user_id IS NULL
                 AND cell.visibility = 'tenant' AND cell.user_id IS NULL""",
            (tenant_id, cell_id),
        ).fetchone()
        if row is None:
            raise BrainValidationError("Engram CellEdge endpoint is not current")
        return EngramSourcePinReceipt(
            endpoint_role=endpoint_role,
            source_id=_text(row["source_id"], "endpoint source"),
            source_revision_id=_text(row["source_revision_id"], "endpoint source revision"),
            record_key=_text(row["source_record_key"], "endpoint record key"),
            cell_id=_text(row["id"], "endpoint cell"),
            content_hash=_text(row["content_hash"], "endpoint content hash"),
            manifest_hash=_text(row["manifest_hash"], "endpoint manifest hash"),
        )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise BrainValidationError(f"persisted {label} is invalid")
    return value


def _positive_int(value: object, label: str) -> int:
    if not isinstance(value, int) or value < 1:
        raise BrainValidationError(f"persisted {label} is invalid")
    return value


def _persisted_grant_receipt(
    row: sqlite3.Row,
) -> tuple[str, tuple[EngramSourcePinReceipt, ...], int | None]:
    """Decode an immutable grant receipt for a revoke after source retirement."""
    source_hash = _text(row["source_hash"], "grant source hash")
    raw_pins = row["source_pins_json"]
    if not isinstance(raw_pins, str):
        raise BrainValidationError("persisted grant source pins are invalid")
    try:
        decoded = json_loads(raw_pins)
        if not is_object_list(decoded) or not decoded:
            raise ValueError
        pins = tuple(EngramSourcePinReceipt.model_validate(pin) for pin in decoded)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise BrainValidationError("persisted grant source pins are invalid") from exc
    raw_authority_revision = row["tenant_authority_revision"]
    authority_revision = (
        None
        if raw_authority_revision is None
        else _positive_int(raw_authority_revision, "grant authority revision")
    )
    return source_hash, pins, authority_revision


__all__ = ("SqliteEngramSourceGrantsMixin",)
