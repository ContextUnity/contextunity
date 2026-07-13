"""Q-evidence extraction for CheapestViable scoring."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from contextunity.core.narrowing import as_float, as_json_dict, as_str


class SynapseQEvidence(Protocol):
    """Minimal synapse shape used for Q lookup (SDK record or plain dict)."""

    def get(self, key: str, default: object = None) -> object: ...


def model_id_from_evidence(record: Mapping[str, object] | SynapseQEvidence) -> str | None:
    action_data = as_json_dict(record.get("action_data"))
    mid = as_str(action_data.get("model_id")).strip() or as_str(action_data.get("model")).strip()
    if mid:
        return mid
    metadata = as_json_dict(record.get("metadata"))
    mid = as_str(metadata.get("model_id")).strip() or as_str(metadata.get("model")).strip()
    return mid or None


def q_from_evidence(record: Mapping[str, object] | SynapseQEvidence) -> float:
    q = as_float(record.get("q_composite"), default=-1.0)
    if q >= 0.0:
        return max(0.0, min(1.0, q))
    # Fall back to mean of partial Q dimensions when composite missing.
    parts = [
        as_float(record.get("q_action"), default=0.5),
        as_float(record.get("q_hypothesis"), default=0.5),
        as_float(record.get("q_relevance"), default=0.5),
    ]
    return max(0.0, min(1.0, sum(parts) / 3.0))


def evidence_id(record: Mapping[str, object] | SynapseQEvidence) -> str:
    rid = as_str(record.get("id")).strip()
    return rid or "anonymous"


def model_quality_from_synapses(
    synapses: Sequence[Mapping[str, object] | SynapseQEvidence],
    model_id: str,
    *,
    default: float,
) -> tuple[float, tuple[str, ...], bool]:
    """Average q_composite for synapses tagged with ``model_id``.

    Returns:
        (quality, evidence_ids, has_evidence)
    """
    matched_q: list[float] = []
    ids: list[str] = []
    for row in synapses:
        mid = model_id_from_evidence(row)
        if mid != model_id:
            continue
        matched_q.append(q_from_evidence(row))
        ids.append(evidence_id(row))
    if not matched_q:
        return default, (), False
    return sum(matched_q) / len(matched_q), tuple(ids), True


__all__ = ["SynapseQEvidence", "model_quality_from_synapses"]
