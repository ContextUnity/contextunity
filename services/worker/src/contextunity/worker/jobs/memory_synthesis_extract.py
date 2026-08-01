"""Candidate extraction for Memory Synthesis."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.narrowing import as_float, as_str
from contextunity.core.pii import contains_pii
from contextunity.core.types import JsonDict, is_json_dict, is_object_list

from .memory_synthesis_contracts import MemorySynthesisCandidate, SynthesisConversationRecord

_NON_SYNTHESIS_FACT_KEYS = frozenset({"total_interactions", "session_count"})
_HEURISTIC_CONFIDENCE = {
    "first_interaction": 0.4,
    "last_interaction": 0.4,
}


def candidate_hash(*, tenant_id: str, user_id: str, fact_key: str, content: str) -> str:
    """Build the synthesis-owned identity for one logical fact slot."""
    return canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="synthesis", fact_key=fact_key),
        tenant_id=tenant_id,
        user_id=user_id,
        cell_kind="fact",
        content=content,
    )


def _str_list(value: object) -> list[str]:
    if not is_object_list(value):
        return []
    return [item for item in (as_str(v) for v in value) if item]


def _conversation_record_metadata(conversation_record: SynthesisConversationRecord) -> JsonDict:
    return conversation_record.metadata


def _conversation_record_id_list(
    conversation_records: Iterable[SynthesisConversationRecord],
) -> list[str]:
    return sorted({str(record.record_id) for record in conversation_records})


def _extract_conversation_record_signals(
    conversation_records: Sequence[SynthesisConversationRecord],
) -> dict[str, str]:
    """Extract bounded non-semantic signals from one user's conversation_record batch."""
    facts: dict[str, str] = {"total_interactions": str(len(conversation_records))}
    dates = [record.created_at.isoformat() for record in conversation_records]
    if dates:
        facts["first_interaction"] = min(dates)
        facts["last_interaction"] = max(dates)

    sessions = {record.session_id for record in conversation_records if record.session_id}
    if sessions:
        facts["session_count"] = str(len(sessions))
    return facts


def _source_hashes(conversation_records: Iterable[SynthesisConversationRecord]) -> list[str]:
    return sorted({record.source_hash for record in conversation_records})


def _graph_run_ids(conversation_records: Iterable[SynthesisConversationRecord]) -> list[str]:
    return sorted({str(record.graph_run_id) for record in conversation_records if record.graph_run_id})


def _synapse_ids(conversation_records: Iterable[SynthesisConversationRecord]) -> list[str]:
    synapse_ids: list[str] = []
    for conversation_record in conversation_records:
        metadata = _conversation_record_metadata(conversation_record)
        synapse_ids.extend(_str_list(metadata.get("synapse_ids")))
    return sorted(set(synapse_ids))


def _metadata_candidates(
    conversation_record: SynthesisConversationRecord, tenant_id: str
) -> list[MemorySynthesisCandidate]:
    metadata = _conversation_record_metadata(conversation_record)
    raw_candidates = metadata.get("synthesis_candidates")
    if not is_object_list(raw_candidates):
        return []
    candidates: list[MemorySynthesisCandidate] = []
    user_id = conversation_record.user_id
    conversation_record_id = str(conversation_record.record_id)
    source_hash = conversation_record.source_hash
    graph_run_id = str(conversation_record.graph_run_id) if conversation_record.graph_run_id else ""
    for raw in raw_candidates:
        if not is_json_dict(raw):
            continue
        fact_key = as_str(raw.get("fact_key")) or "conversation_record_candidate"
        content = as_str(raw.get("content")).strip()
        if not content:
            continue
        candidates.append(
            MemorySynthesisCandidate(
                tenant_id=tenant_id,
                user_id=user_id,
                fact_key=fact_key,
                content=content,
                confidence=as_float(raw.get("confidence")) or 0.55,
                source_conversation_record_ids=[conversation_record_id] if conversation_record_id else [],
                source_hashes=[source_hash] if source_hash else [],
                source_synapse_ids=_str_list(raw.get("synapse_ids")) or _str_list(metadata.get("synapse_ids")),
                graph_run_ids=[graph_run_id] if graph_run_id else [],
                content_hash=candidate_hash(tenant_id=tenant_id, user_id=user_id, fact_key=fact_key, content=content),
            )
        )
    return candidates


def extract_candidate_cells(
    conversation_records: Sequence[SynthesisConversationRecord], *, tenant_id: str
) -> list[MemorySynthesisCandidate]:
    """Extract deterministic candidate BrainCells from old conversation_records."""
    by_user: dict[str, list[SynthesisConversationRecord]] = {}
    for conversation_record in conversation_records:
        user_id = conversation_record.user_id
        by_user.setdefault(user_id, []).append(conversation_record)

    candidates: list[MemorySynthesisCandidate] = []
    for user_id, user_conversation_records in by_user.items():
        facts = _extract_conversation_record_signals(user_conversation_records)
        for fact_key, fact_value in facts.items():
            if fact_key in _NON_SYNTHESIS_FACT_KEYS:
                continue
            content = str(fact_value).strip()
            if not content:
                continue
            candidates.append(
                MemorySynthesisCandidate(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    fact_key=fact_key,
                    content=content,
                    confidence=_HEURISTIC_CONFIDENCE.get(fact_key, 0.55),
                    source_conversation_record_ids=_conversation_record_id_list(user_conversation_records),
                    source_hashes=_source_hashes(user_conversation_records),
                    source_synapse_ids=_synapse_ids(user_conversation_records),
                    graph_run_ids=_graph_run_ids(user_conversation_records),
                    content_hash=candidate_hash(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        fact_key=fact_key,
                        content=content,
                    ),
                )
            )
    for conversation_record in conversation_records:
        candidates.extend(_metadata_candidates(conversation_record, tenant_id))
    return candidates


_HEURISTIC_FACT_KEYS = frozenset({"first_interaction", "last_interaction"})


def _merge_candidates(left: MemorySynthesisCandidate, right: MemorySynthesisCandidate) -> MemorySynthesisCandidate:
    """Merge provenance; prefer non-heuristic fact_key and higher confidence content."""
    prefer_right_key = left.fact_key in _HEURISTIC_FACT_KEYS and right.fact_key not in _HEURISTIC_FACT_KEYS
    prefer_right_body = right.confidence > left.confidence or (right.confidence == left.confidence and prefer_right_key)
    primary = right if prefer_right_body else left
    fact_key = right.fact_key if prefer_right_key else primary.fact_key
    content = primary.content
    return primary.model_copy(
        update={
            "fact_key": fact_key,
            "content": content,
            "content_hash": candidate_hash(
                tenant_id=primary.tenant_id,
                user_id=primary.user_id,
                fact_key=fact_key,
                content=content,
            ),
            "source_conversation_record_ids": sorted(
                set(left.source_conversation_record_ids + right.source_conversation_record_ids)
            ),
            "source_hashes": sorted(set(left.source_hashes + right.source_hashes)),
            "source_synapse_ids": sorted(set(left.source_synapse_ids + right.source_synapse_ids)),
            "graph_run_ids": sorted(set(left.graph_run_ids + right.graph_run_ids)),
            "confidence": max(left.confidence, right.confidence),
        }
    )


def _content_identity(candidate: MemorySynthesisCandidate) -> tuple[str, str, str]:
    return (candidate.tenant_id, candidate.user_id, candidate.content.strip().lower())


def dedupe_candidates(candidates: list[MemorySynthesisCandidate]) -> tuple[list[MemorySynthesisCandidate], int]:
    """Merge duplicates by content hash, then by normalized content identity.

    The second pass collapses heuristic vs metadata candidates that express the
    same fact text under different fact_key / content_hash values.
    """
    by_hash: dict[str, MemorySynthesisCandidate] = {}
    duplicates = 0
    for candidate in candidates:
        existing = by_hash.get(candidate.content_hash)
        if existing is None:
            by_hash[candidate.content_hash] = candidate
            continue
        duplicates += 1
        by_hash[candidate.content_hash] = _merge_candidates(existing, candidate)

    by_content: dict[tuple[str, str, str], MemorySynthesisCandidate] = {}
    for candidate in by_hash.values():
        key = _content_identity(candidate)
        existing = by_content.get(key)
        if existing is None:
            by_content[key] = candidate
            continue
        duplicates += 1
        by_content[key] = _merge_candidates(existing, candidate)
    return list(by_content.values()), duplicates


__all__ = [
    "candidate_hash",
    "contains_pii",
    "dedupe_candidates",
    "extract_candidate_cells",
]
