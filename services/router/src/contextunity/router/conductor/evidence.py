"""BrainSynapse → CheapestViable Q evidence (canonical Synapse API only)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from contextunity.core.narrowing import as_float, as_json_dict, as_str
from contextunity.core.types import JsonDict, is_json_dict


class SynapseQueryClient(Protocol):
    """Minimal brain client surface for model-selection Q reads."""

    async def query_synapses(
        self,
        *,
        tenant_id: str | None = None,
        action_type: str | None = None,
        agent_id: str | None = None,
        node_role: str | None = None,
        status: str | None = None,
        scope_path: str | None = None,
        min_q: float = 0.6,
        limit: int = 5,
    ) -> Sequence[Mapping[str, object]]: ...


def synapse_record_to_evidence(record: Mapping[str, object]) -> JsonDict:
    """Normalize one Synapse row (SDK TypedDict or fixture dict) to evidence mapping."""
    action_data = as_json_dict(record.get("action_data"))
    metadata = as_json_dict(record.get("metadata"))
    return {
        "id": as_str(record.get("id")),
        "action_type": as_str(record.get("action_type")),
        "node_role": as_str(record.get("node_role")),
        "scope_path": as_str(record.get("scope_path")),
        "q_composite": as_float(record.get("q_composite"), default=-1.0),
        "q_action": as_float(record.get("q_action"), default=0.5),
        "q_hypothesis": as_float(record.get("q_hypothesis"), default=0.5),
        "q_relevance": as_float(record.get("q_relevance"), default=0.5),
        "action_data": action_data,
        "metadata": metadata,
    }


def synapses_to_evidence(rows: Sequence[object]) -> list[JsonDict]:
    """Normalize JsonDict fixture rows (and Mapping[str, object] SDK rows)."""
    out: list[JsonDict] = []
    for row in rows:
        if is_json_dict(row):
            out.append(synapse_record_to_evidence(row))
    return out


async def load_model_q_evidence(
    client: SynapseQueryClient,
    *,
    tenant_id: str,
    task_type: str,
    node_role: str,
    scope_path: str | None = None,
    limit: int = 25,
) -> list[JsonDict]:
    """Read BrainSynapse rows for cost-aware selection via canonical query API."""
    records = await client.query_synapses(
        tenant_id=tenant_id,
        action_type=task_type,
        node_role=node_role,
        scope_path=scope_path,
        min_q=0.0,
        limit=limit,
    )
    return [synapse_record_to_evidence(record) for record in records]


__all__ = [
    "SynapseQueryClient",
    "load_model_q_evidence",
    "synapse_record_to_evidence",
    "synapses_to_evidence",
]
