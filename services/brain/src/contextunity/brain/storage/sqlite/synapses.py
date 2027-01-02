"""BrainSynapse storage operations — Flat Memory Phase B (SQLite implementation).

Contract-compatible with ``postgres/store/synapses.py``. SQLite has no
generated-column support in this codepath, so ``q_composite`` is computed in
Python via the shared ``reward_constants.q_composite`` formula and stored
alongside the three inputs.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core.config import get_core_config
from contextunity.brain.core.exceptions import SynapseDataContractError, SynapseDecayDisabledError
from contextunity.brain.reward_constants import clamp_q
from contextunity.brain.reward_constants import q_composite as compute_q_composite
from contextunity.brain.storage.synapse_row_contract import (
    SYNAPSE_LOCK_FIELDS,
    SYNAPSE_QUERY_FIELDS,
    SYNAPSE_UPDATE_FIELDS,
    SynapseQIdempotencyLedger,
    SynapseQUpdateCommand,
    SynapseQUpdateReceipt,
    plan_synapse_q_updates,
    require_persisted_q_triplet,
    require_unique_synapse_ids,
    strip_synapse_ledgers,
    synapse_q_update_receipts,
    validate_synapse_query_row,
    validate_synapse_record_result,
)

from .codecs import json_dumps, sqlite_cell
from .connection import SqliteConnectionMixin

_SYNAPSE_COLUMNS = SYNAPSE_QUERY_FIELDS


def _json_object_cell(row: sqlite3.Row, column: str) -> JsonDict:
    raw = sqlite_cell(row, column)
    if not isinstance(raw, str):
        raise SynapseDataContractError(f"Persisted BrainSynapse {column} must be JSON text")
    try:
        decoded = json_loads(raw)
    except ValueError as exc:
        raise SynapseDataContractError(
            f"Persisted BrainSynapse {column} must be a JSON object"
        ) from exc
    if not is_json_dict(decoded):
        raise SynapseDataContractError(f"Persisted BrainSynapse {column} must be a JSON object")
    return decoded


def _row_to_synapse_dict(row: sqlite3.Row) -> JsonDict:
    if tuple(row.keys()) != _SYNAPSE_COLUMNS:
        raise SynapseDataContractError("Persisted BrainSynapse row has an invalid key set")
    out: dict[str, object] = {}
    for column in _SYNAPSE_COLUMNS:
        if column in ("action_data", "metadata"):
            out[column] = _json_object_cell(row, column)
        else:
            out[column] = sqlite_cell(row, column)
    return validate_synapse_query_row(out)


def _row_to_lock_dict(row: sqlite3.Row, metadata: JsonDict) -> dict[str, object]:
    return {
        **{column: sqlite_cell(row, column) for column in SYNAPSE_LOCK_FIELDS},
        "metadata_type": "object",
        **{f"has_{ledger.value}": ledger.value in metadata for ledger in SynapseQIdempotencyLedger},
        **{ledger.value: metadata.get(ledger.value) for ledger in SynapseQIdempotencyLedger},
    }


class SynapsesMixin(SqliteConnectionMixin):
    """SQLite BrainSynapse operations matching the Postgres contract."""

    async def record_synapse(
        self,
        *,
        tenant_id: str,
        agent_id: str,
        action_type: str,
        action_data: JsonDict | None = None,
        action_data_ref: str | None = None,
        thought_trace_ref: str | None = None,
        content_hash: str | None = None,
        graph_name: str | None = None,
        graph_run_id: str | None = None,
        node_id: str | None = None,
        node_name: str | None = None,
        node_role: str = "worker",
        scope_path: str | None = None,
        context_summary: str | None = None,
        client_id: str | None = None,
        fault_class: str | None = None,
        status: str = "active",
        q_action: float = 0.5,
        q_hypothesis: float = 0.5,
        q_relevance: float = 0.5,
        metadata: JsonDict | None = None,
    ) -> JsonDict:
        """Insert one BrainSynapse row; returns the generated id/Q-values/timestamp."""
        metadata = strip_synapse_ledgers(metadata, SynapseQIdempotencyLedger.AGING)
        record_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        clamped_action = clamp_q(q_action)
        clamped_hypothesis = clamp_q(q_hypothesis)
        clamped_relevance = clamp_q(q_relevance)
        composite = compute_q_composite(clamped_action, clamped_hypothesis, clamped_relevance)

        with self._get_connection() as db:
            _ = db.execute(
                """
                INSERT INTO synapses (
                    id, tenant_id, agent_id, graph_name, graph_run_id, node_id, node_name,
                    action_type, action_data, action_data_ref, context_summary,
                    thought_trace_ref, content_hash, client_id, node_role, fault_class,
                    status, q_action, q_hypothesis, q_relevance, q_composite, scope_path,
                    metadata, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    tenant_id,
                    agent_id,
                    graph_name,
                    graph_run_id,
                    node_id,
                    node_name,
                    action_type,
                    json_dumps(action_data or {}),
                    action_data_ref,
                    context_summary,
                    thought_trace_ref,
                    content_hash,
                    client_id,
                    node_role,
                    fault_class,
                    status,
                    clamped_action,
                    clamped_hypothesis,
                    clamped_relevance,
                    composite,
                    scope_path,
                    json_dumps(metadata),
                    now,
                    now,
                ),
            )
            db.commit()

        return validate_synapse_record_result(
            {
                "id": record_id,
                "agent_id": agent_id,
                "action_type": action_type,
                "node_role": node_role,
                "status": status,
                "q_action": clamped_action,
                "q_hypothesis": clamped_hypothesis,
                "q_relevance": clamped_relevance,
                "q_composite": composite,
                "scope_path": scope_path,
                "metadata": metadata,
                "created_at": now,
                "updated_at": now,
            }
        )

    async def query_synapses(
        self,
        *,
        tenant_id: str,
        action_type: str | None = None,
        agent_id: str | None = None,
        node_role: str | None = None,
        status: str | None = None,
        scope_path: str | None = None,
        min_q: float = 0.6,
        limit: int = 5,
    ) -> list[JsonDict]:
        """Query Synapses ranked by ``q_composite DESC``, bounded by ``limit``.

        ``status`` filters exactly when given; omitted, it defaults to the
        production-learning set (``active``, ``confirmed``).
        """
        clauses = ["tenant_id = ?", "q_composite >= ?"]
        params: list[object] = [tenant_id, min_q]

        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        else:
            clauses.append("status IN ('active', 'confirmed')")

        if action_type is not None:
            clauses.append("action_type = ?")
            params.append(action_type)
        if agent_id is not None:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if node_role is not None:
            clauses.append("node_role = ?")
            params.append(node_role)
        if scope_path is not None:
            clauses.append("(scope_path = ? OR substr(scope_path, 1, length(?) + 1) = ? || '.')")
            params.extend([scope_path, scope_path, scope_path])

        params.append(limit)

        with self._get_connection() as db:
            try:
                rows: list[sqlite3.Row] = db.execute(
                    f"""
                    SELECT {", ".join(_SYNAPSE_COLUMNS)}
                    FROM synapses
                    WHERE {" AND ".join(clauses)}
                    ORDER BY q_composite DESC, cu_utc(updated_at) DESC, id ASC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()
            except sqlite3.OperationalError as exc:
                if "user-defined function" not in str(exc):
                    raise
                raise SynapseDataContractError(
                    "Persisted BrainSynapse updated_at must be an offset timestamp"
                ) from exc

        return [_row_to_synapse_dict(row) for row in rows]

    async def update_synapse_q(
        self,
        *,
        tenant_id: str,
        synapse_id: str,
        q_action: float | None = None,
        q_hypothesis: float | None = None,
        q_relevance: float | None = None,
        fault_class: str | None = None,
        status: str | None = None,
        metadata_patch: JsonDict | None = None,
        idempotency_key: str | None = None,
    ) -> JsonDict | None:
        """Update Q-values/fault/status on one tenant-owned Synapse.

        Unset (``None``) fields are left unchanged. ``metadata_patch`` is
        shallow-merged into existing metadata (never replaces it wholesale).
        Returns ``None`` if no row with that id exists for this tenant.

        ``idempotency_key`` (a ``review_id`` or ``event_id``) makes replay
        safe: if this key was already applied to this Synapse (recorded in
        ``metadata.processed_reward_events``), the call is a no-op that
        returns the current values from the stored Synapse.
        """
        receipts = await self.apply_synapse_q_updates(
            tenant_id=tenant_id,
            updates=[
                SynapseQUpdateCommand(
                    synapse_id=synapse_id,
                    q_action=q_action,
                    q_hypothesis=q_hypothesis,
                    q_relevance=q_relevance,
                    fault_class=fault_class,
                    status=status,
                    metadata_patch=metadata_patch,
                    idempotency_key=idempotency_key,
                )
            ],
        )
        return receipts[0].row

    async def apply_synapse_q_updates(
        self, *, tenant_id: str, updates: Sequence[SynapseQUpdateCommand]
    ) -> list[SynapseQUpdateReceipt]:
        """Apply fenced updates under one ``BEGIN IMMEDIATE`` write lock."""
        ids = require_unique_synapse_ids([command.synapse_id for command in updates])
        if not ids:
            return []
        with self._get_connection() as db:
            _ = db.execute("BEGIN IMMEDIATE")
            rows: list[sqlite3.Row] = db.execute(
                f"""
                SELECT {", ".join(SYNAPSE_LOCK_FIELDS)}, metadata FROM synapses
                WHERE tenant_id = ? AND id IN (SELECT value FROM json_each(?))
                """,
                (tenant_id, json_dumps(ids)),
            ).fetchall()
            stored = {sqlite_cell(row, "id"): _json_object_cell(row, "metadata") for row in rows}
            locked = map(_row_to_lock_dict, rows, stored.values())
            plans = plan_synapse_q_updates(ids, updates, locked)
            batch: list[tuple[object, ...]] = []
            for synapse_id, _, row, intent in plans:
                if row is None or intent is None:
                    continue
                final = {**row, **intent.model_dump(exclude_none=True)}
                q_values = require_persisted_q_triplet(
                    final["q_action"], final["q_hypothesis"], final["q_relevance"]
                )
                scores = (*q_values.values(), compute_q_composite(**q_values))
                merged: JsonDict | None = None
                if intent.metadata_patch is not None or intent.next_ledger is not None:
                    merged = {**stored[synapse_id], **(intent.metadata_patch or {})}
                if merged is not None and intent.next_ledger is not None:
                    merged[intent.idempotency_ledger.value] = [*intent.next_ledger]
                cells = (intent.fault_class, intent.status, json_dumps(merged))
                batch.append((synapse_id, *scores, *cells))
            written: list[sqlite3.Row] = []
            if batch:
                written = db.execute(
                    f"""
                    WITH batch(id, q_action, q_hypothesis, q_relevance, q_composite,
                               fault_class, status, metadata)
                    AS (VALUES {", ".join(["(?, ?, ?, ?, ?, ?, ?, ?)"] * len(batch))})
                    UPDATE synapses SET
                        q_action = batch.q_action, q_hypothesis = batch.q_hypothesis,
                        q_relevance = batch.q_relevance, q_composite = batch.q_composite,
                        fault_class = COALESCE(batch.fault_class, synapses.fault_class),
                        status = COALESCE(batch.status, synapses.status),
                        metadata = COALESCE(batch.metadata, synapses.metadata),
                        updated_at = ?
                    FROM batch WHERE synapses.id = batch.id AND synapses.tenant_id = ?
                    RETURNING {", ".join(SYNAPSE_UPDATE_FIELDS)}
                    """,
                    [
                        *(cell for values in batch for cell in values),
                        datetime.now(timezone.utc).isoformat(),
                        tenant_id,
                    ],
                ).fetchall()
            return synapse_q_update_receipts(plans, map(dict, written))

    async def decay_synapses(self, *, tenant_id: str, factor: float = 0.99) -> int:
        """Phase 5 Consolidation Cycle Q-decay hook — disabled by default.

        Raises:
            SynapseDecayDisabledError: ``brain.yml: synapses.decay_enabled`` is ``False``.
        """
        if not get_core_config().synapses.decay_enabled:
            raise SynapseDecayDisabledError(tenant_id=tenant_id)
        raise NotImplementedError("Synapse decay ships with the Phase 5 Consolidation Cycle")


__all__ = ["SynapsesMixin"]
