"""BrainSynapse storage operations — Flat Memory learning-trace store (Postgres).

Implements ``record_synapse`` / ``query_synapses`` / ``update_synapse_q`` /
``decay_synapses`` over the canonical ``synapses`` table.
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Sequence

from contextunity.core.types import JsonDict
from psycopg.types.json import Jsonb

from contextunity.brain.core.config import get_core_config
from contextunity.brain.core.exceptions import SynapseDecayDisabledError
from contextunity.brain.reward_constants import clamp_q
from contextunity.brain.storage.synapse_row_contract import (
    SYNAPSE_LOCK_FIELDS,
    SYNAPSE_QUERY_FIELDS,
    SYNAPSE_UPDATE_FIELDS,
    SynapseQIdempotencyLedger,
    SynapseQUpdateCommand,
    SynapseQUpdateDisposition,
    SynapseQUpdatePlan,
    SynapseQUpdateReceipt,
    plan_synapse_q_updates,
    require_unique_synapse_ids,
    strip_synapse_ledgers,
    synapse_q_update_receipts,
    validate_synapse_query_row,
    validate_synapse_record_result,
)

from .base import PostgresStoreBase
from .helpers import fetch_all_normalized

_SYNAPSE_COLUMNS = ", ".join(
    "scope_path::text" if name == "scope_path" else name for name in SYNAPSE_QUERY_FIELDS
)
_LEDGER_COLUMNS = ", ".join(
    f"metadata ? '{ledger.value}' AS has_{ledger.value}, "
    f"metadata->'{ledger.value}' AS {ledger.value}"
    for ledger in SynapseQIdempotencyLedger
)


class SynapsesMixin(PostgresStoreBase, ABC):
    """Mixin that adds BrainSynapse CRUD operations to the PostgresStore.

    Requires the host class to provide ``tenant_connection(tenant_id)``.
    """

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
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                """
                INSERT INTO synapses (
                    tenant_id, agent_id, graph_name, graph_run_id, node_id, node_name,
                    action_type, action_data, action_data_ref, context_summary,
                    thought_trace_ref, content_hash, client_id, node_role, fault_class,
                    status, q_action, q_hypothesis, q_relevance, scope_path, metadata
                ) VALUES (
                    %(tenant_id)s, %(agent_id)s, %(graph_name)s, %(graph_run_id)s,
                    %(node_id)s, %(node_name)s, %(action_type)s, %(action_data)s,
                    %(action_data_ref)s, %(context_summary)s, %(thought_trace_ref)s,
                    %(content_hash)s, %(client_id)s, %(node_role)s, %(fault_class)s,
                    %(status)s, %(q_action)s, %(q_hypothesis)s, %(q_relevance)s,
                    %(scope_path)s::ltree, %(metadata)s
                )
                RETURNING id, agent_id, action_type, node_role, status,
                          q_action, q_hypothesis, q_relevance, q_composite,
                          scope_path::text, metadata, created_at, updated_at
                """,
                {
                    "tenant_id": tenant_id,
                    "agent_id": agent_id,
                    "graph_name": graph_name,
                    "graph_run_id": graph_run_id,
                    "node_id": node_id,
                    "node_name": node_name,
                    "action_type": action_type,
                    "action_data": Jsonb(action_data or {}),
                    "action_data_ref": action_data_ref,
                    "context_summary": context_summary,
                    "thought_trace_ref": thought_trace_ref,
                    "content_hash": content_hash,
                    "client_id": client_id,
                    "node_role": node_role,
                    "fault_class": fault_class,
                    "status": status,
                    "q_action": clamp_q(q_action),
                    "q_hypothesis": clamp_q(q_hypothesis),
                    "q_relevance": clamp_q(q_relevance),
                    "scope_path": scope_path,
                    "metadata": Jsonb(
                        strip_synapse_ledgers(metadata, SynapseQIdempotencyLedger.AGING)
                    ),
                },
            )
        return validate_synapse_record_result(rows[0])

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
        production-learning set (``active``, ``confirmed``) so callers never
        have to spell that out for the common case.
        """
        status_clause = (
            "status = %(status)s" if status is not None else "status IN ('active', 'confirmed')"
        )
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                f"""
                SELECT {_SYNAPSE_COLUMNS}
                FROM synapses
                WHERE tenant_id = %(tenant_id)s
                  AND {status_clause}
                  AND q_composite >= %(min_q)s
                  AND (%(action_type)s::text IS NULL OR action_type = %(action_type)s::text)
                  AND (%(agent_id)s::text IS NULL OR agent_id = %(agent_id)s::text)
                  AND (%(node_role)s::text IS NULL OR node_role = %(node_role)s::text)
                  AND (%(scope_path)s::text IS NULL OR scope_path <@ %(scope_path)s::text::ltree)
                ORDER BY q_composite DESC, updated_at DESC, id ASC
                LIMIT %(limit)s
                """,
                {
                    "tenant_id": tenant_id,
                    "status": status,
                    "min_q": min_q,
                    "action_type": action_type,
                    "agent_id": agent_id,
                    "node_role": node_role,
                    "scope_path": scope_path,
                    "limit": limit,
                },
            )
        return [validate_synapse_query_row(row) for row in rows]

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
        shallow-merged into existing metadata. Returns ``None`` if no row with
        that id exists for this tenant.

        ``idempotency_key`` (a ``review_id`` or ``event_id``) makes replay
        safe: a key already in ``metadata.processed_reward_events`` is a no-op
        that returns the current values.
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
        """Apply fenced updates with one row-locking read and one bulk write.

        A batch of aging commands skips rows a peer transaction holds and reports them as
        ``CONFLICT``, so aging never waits for a row lock. A batch with any reward waits,
        unless every command is a keyed reward its row already records.
        One statement resolves the ids, tests existence, and locks, so all three agree.
        """
        if not updates:
            return []
        async with await self.tenant_connection(tenant_id) as conn:
            # PostgreSQL alone decides which spellings are UUIDs and which are the same one.
            # ``stored`` tells a row the lock skips from one that does not exist.
            skip_locked = all(
                command.idempotency_ledger is SynapseQIdempotencyLedger.AGING for command in updates
            )
            # A reward takes the lock its write takes, so a peer that only references the row
            # by foreign key does not block it.
            locks = ["FOR UPDATE SKIP LOCKED" if skip_locked else "FOR NO KEY UPDATE"]
            if not skip_locked and all(command.idempotency_key is not None for command in updates):
                # Rewards that are all recorded already write nothing, so they need no lock.
                locks.insert(0, "")
            plans: list[SynapseQUpdatePlan] = []
            for lock in locks:
                resolved = await fetch_all_normalized(
                    conn,
                    f"""
                    WITH locked AS (
                        SELECT {", ".join(SYNAPSE_LOCK_FIELDS)},
                               jsonb_typeof(metadata) AS metadata_type, {_LEDGER_COLUMNS}
                        FROM synapses
                        WHERE tenant_id = %(tenant_id)s AND id = ANY(%(synapse_ids)s::uuid[])
                        ORDER BY id {lock}
                    )
                    SELECT t.id::text AS requested_id, EXISTS (
                        SELECT 1 FROM synapses AS s WHERE s.tenant_id = %(tenant_id)s AND s.id = t.id
                    ) AS stored, locked.*
                    FROM unnest(%(synapse_ids)s::uuid[]) WITH ORDINALITY AS t(id, ord)
                    LEFT JOIN locked ON locked.id = t.id ORDER BY t.ord
                    """,
                    {
                        "tenant_id": tenant_id,
                        "synapse_ids": [command.synapse_id for command in updates],
                    },
                )
                ids = require_unique_synapse_ids([str(row["requested_id"]) for row in resolved])
                stored = {str(row["requested_id"]) for row in resolved if row["stored"]}
                rows = [
                    {name: row[name] for name in row if name not in ("requested_id", "stored")}
                    for row in resolved
                    if row["id"] is not None
                ]
                plans = plan_synapse_q_updates(
                    ids, updates, rows, skipped=stored if skip_locked else frozenset()
                )
                if all(plan.disposition is SynapseQUpdateDisposition.REPLAYED for plan in plans):
                    break
            batch = [
                plan.intent.model_dump(exclude={"next_ledger"}) for plan in plans if plan.intent
            ]
            written: list[dict[str, object]] = []
            if batch:
                # Metadata merges inside PostgreSQL so stored numbers keep full precision.
                written = await fetch_all_normalized(
                    conn,
                    f"""
                    UPDATE synapses AS s SET
                        q_action = COALESCE(batch.q_action, s.q_action),
                        q_hypothesis = COALESCE(batch.q_hypothesis, s.q_hypothesis),
                        q_relevance = COALESCE(batch.q_relevance, s.q_relevance),
                        fault_class = COALESCE(batch.fault_class, s.fault_class),
                        status = COALESCE(batch.status, s.status),
                        metadata = CASE WHEN jsonb_typeof(batch.metadata_patch) = 'object'
                            THEN s.metadata || batch.metadata_patch ELSE s.metadata END
                        || CASE WHEN batch.idempotency_key IS NULL THEN '{{}}'::jsonb
                            ELSE jsonb_build_object(
                                batch.idempotency_ledger,
                                COALESCE(s.metadata->batch.idempotency_ledger, '[]'::jsonb)
                                || to_jsonb(ARRAY[batch.idempotency_key])
                            ) END,
                        updated_at = now()
                    FROM jsonb_to_recordset(%(batch)s::jsonb) AS batch(
                        synapse_id uuid, q_action double precision, q_hypothesis double precision,
                        q_relevance double precision, fault_class text, status text,
                        metadata_patch jsonb, idempotency_key text, idempotency_ledger text
                    )
                    WHERE s.id = batch.synapse_id AND s.tenant_id = %(tenant_id)s
                    RETURNING {", ".join(f"s.{name}" for name in SYNAPSE_UPDATE_FIELDS)}
                    """,
                    {"tenant_id": tenant_id, "batch": Jsonb(batch)},
                )
            return synapse_q_update_receipts(plans, written)

    async def decay_synapses(self, *, tenant_id: str, factor: float = 0.99) -> int:
        """Phase 5 Consolidation Cycle Q-decay hook — disabled by default.

        Raises:
            SynapseDecayDisabledError: ``brain.yml: synapses.decay_enabled`` is ``False``.
        """
        if not get_core_config().synapses.decay_enabled:
            raise SynapseDecayDisabledError(tenant_id=tenant_id)
        raise NotImplementedError("Synapse decay ships with the Phase 5 Consolidation Cycle")


__all__ = ["SynapsesMixin"]
