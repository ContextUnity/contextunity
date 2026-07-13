"""Candidate extraction for Memory Synthesis."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from contextunity.core.braincell_identity import source_owned_content_hash
from contextunity.core.narrowing import as_float, as_str
from contextunity.core.pii import contains_pii
from contextunity.core.types import JsonDict, is_json_dict, is_object_list

from .memory_synthesis_contracts import MemorySynthesisCandidate, SynthesisEpisode

_NON_SYNTHESIS_FACT_KEYS = frozenset({"total_interactions", "session_count"})
_HEURISTIC_CONFIDENCE = {
    "first_interaction": 0.4,
    "last_interaction": 0.4,
}


def candidate_hash(*, tenant_id: str, user_id: str, fact_key: str, content: str) -> str:
    """Build the synthesis-owned identity for one logical fact slot."""
    return source_owned_content_hash(
        producer="synthesis",
        tenant_id=tenant_id,
        user_id=user_id,
        cell_kind="fact",
        content=content,
        producer_key=fact_key,
    )


def _str_list(value: object) -> list[str]:
    if not is_object_list(value):
        return []
    return [item for item in (as_str(v) for v in value) if item]


def _episode_metadata(episode: SynthesisEpisode) -> JsonDict:
    metadata = episode.get("metadata")
    return metadata if is_json_dict(metadata) else {}


def _episode_id_list(episodes: Iterable[SynthesisEpisode]) -> list[str]:
    ids: list[str] = []
    for episode in episodes:
        episode_id = as_str(episode.get("id"))
        if episode_id:
            ids.append(episode_id)
    return sorted(set(ids))


def _extract_episode_signals(episodes: Sequence[SynthesisEpisode]) -> dict[str, str]:
    """Extract bounded non-semantic signals from one user's episode batch."""
    facts: dict[str, str] = {"total_interactions": str(len(episodes))}
    dates = [episode.get("created_at", "") for episode in episodes if episode.get("created_at")]
    if dates:
        facts["first_interaction"] = min(dates)
        facts["last_interaction"] = max(dates)

    sessions: set[object] = set()
    for episode in episodes:
        metadata = episode.get("metadata")
        if isinstance(metadata, dict):
            session_id = metadata.get("session_id")
            if session_id is not None:
                sessions.add(session_id)
    if sessions:
        facts["session_count"] = str(len(sessions))
    return facts


def _source_hashes(episodes: Iterable[SynthesisEpisode]) -> list[str]:
    hashes: list[str] = []
    for episode in episodes:
        metadata = _episode_metadata(episode)
        source_hash = as_str(episode.get("source_hash")) or as_str(metadata.get("source_hash"))
        if source_hash:
            hashes.append(source_hash)
    return sorted(set(hashes))


def _graph_run_ids(episodes: Iterable[SynthesisEpisode]) -> list[str]:
    run_ids: list[str] = []
    for episode in episodes:
        metadata = _episode_metadata(episode)
        graph_run_id = as_str(episode.get("graph_run_id")) or as_str(metadata.get("graph_run_id"))
        if graph_run_id:
            run_ids.append(graph_run_id)
    return sorted(set(run_ids))


def _synapse_ids(episodes: Iterable[SynthesisEpisode]) -> list[str]:
    synapse_ids: list[str] = []
    for episode in episodes:
        metadata = _episode_metadata(episode)
        synapse_ids.extend(_str_list(metadata.get("synapse_ids")))
    return sorted(set(synapse_ids))


def _metadata_candidates(episode: SynthesisEpisode, tenant_id: str) -> list[MemorySynthesisCandidate]:
    metadata = _episode_metadata(episode)
    raw_candidates = metadata.get("synthesis_candidates")
    if not is_object_list(raw_candidates):
        return []
    candidates: list[MemorySynthesisCandidate] = []
    user_id = as_str(episode.get("user_id")) or "unknown"
    episode_id = as_str(episode.get("id"))
    source_hash = as_str(episode.get("source_hash")) or as_str(metadata.get("source_hash"))
    graph_run_id = as_str(episode.get("graph_run_id")) or as_str(metadata.get("graph_run_id"))
    for raw in raw_candidates:
        if not is_json_dict(raw):
            continue
        fact_key = as_str(raw.get("fact_key")) or "episode_candidate"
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
                source_episode_ids=[episode_id] if episode_id else [],
                source_hashes=[source_hash] if source_hash else [],
                source_synapse_ids=_str_list(raw.get("synapse_ids")) or _str_list(metadata.get("synapse_ids")),
                graph_run_ids=[graph_run_id] if graph_run_id else [],
                content_hash=candidate_hash(tenant_id=tenant_id, user_id=user_id, fact_key=fact_key, content=content),
            )
        )
    return candidates


def extract_candidate_cells(episodes: Sequence[SynthesisEpisode], *, tenant_id: str) -> list[MemorySynthesisCandidate]:
    """Extract deterministic candidate BrainCells from old episodes."""
    by_user: dict[str, list[SynthesisEpisode]] = {}
    for episode in episodes:
        user_id = as_str(episode.get("user_id")) or "unknown"
        by_user.setdefault(user_id, []).append(episode)

    candidates: list[MemorySynthesisCandidate] = []
    for user_id, user_episodes in by_user.items():
        facts = _extract_episode_signals(user_episodes)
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
                    source_episode_ids=_episode_id_list(user_episodes),
                    source_hashes=_source_hashes(user_episodes),
                    source_synapse_ids=_synapse_ids(user_episodes),
                    graph_run_ids=_graph_run_ids(user_episodes),
                    content_hash=candidate_hash(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        fact_key=fact_key,
                        content=content,
                    ),
                )
            )
    for episode in episodes:
        candidates.extend(_metadata_candidates(episode, tenant_id))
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
            "source_episode_ids": sorted(set(left.source_episode_ids + right.source_episode_ids)),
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
