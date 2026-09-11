"""Brain-owned generation of disposable, parent-pinned Engram Views."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self
from uuid import UUID

from contextunity.core.engram_view import (
    ENGRAM_VIEW_MAX_LINES,
    EngramViewIndex,
    EngramViewLine,
    EngramViewPinState,
    EngramViewPromptCacheMetadata,
    EngramViewStatus,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_dumps
from contextunity.core.toon import (
    EncodedSection,
    StructuredBrainCellRow,
    StructuredCellEdgeRow,
    StructuredSection,
    TOONCodecDecision,
    TOONCodecError,
    decode_engram_evidence_section,
    encode_engram_evidence_section,
)

from contextunity.brain.engrams.view_fidelity import EngramViewReductionEligibility
from contextunity.brain.engrams.view_fidelity import fidelity_canary as markdown_fidelity_canary


class EngramViewPolicySettings:
    """Resolved C0 bounds passed from Brain composition, never caller input."""

    def __init__(
        self,
        *,
        enabled: bool,
        structured_codec_enabled: bool,
        codec: str | None = None,
        max_index_bytes: int,
        max_sections: int,
        minimum_savings_percent: int,
        max_fidelity_delta: int,
    ) -> None:
        self.enabled = enabled
        self.structured_codec_enabled = structured_codec_enabled
        self.codec = codec
        self.max_index_bytes = max_index_bytes
        self.max_sections = max_sections
        self.minimum_savings_percent = minimum_savings_percent
        self.max_fidelity_delta = max_fidelity_delta


@dataclass(frozen=True)
class EngramViewGeneration:
    """One typed projection result; unavailable is an expected domain outcome."""

    view: EngramViewIndex | None
    engram_id: UUID
    revision: int
    source_hash: str
    parent_content_hash: str
    status: EngramViewStatus
    pin_state: EngramViewPinState

    @classmethod
    def unavailable(cls, record: EngramRecord) -> EngramViewGeneration:
        """Return the bounded expected result for an ineligible projection."""
        return cls(
            None,
            record.engram_id,
            record.revision,
            record.source_hash,
            record.content_hash,
            "fidelity_failed",
            "pin_degraded",
        )

    @classmethod
    def from_view(cls, view: EngramViewIndex) -> EngramViewGeneration:
        """Bind a successful result to its persisted view lifecycle state."""
        return cls(
            view,
            view.engram_id,
            view.revision,
            view.source_hash,
            view.parent_content_hash,
            view.status,
            view.pin_state,
        )

    def pin_stale(self) -> EngramViewGeneration:
        """Record that this exact persisted parent pin no longer matches Brain's current parent."""
        return self.__class__(
            None,
            self.engram_id,
            self.revision,
            self.source_hash,
            self.parent_content_hash,
            self.status,
            "pin_stale",
        )

    @classmethod
    def from_persistence(cls, row: Mapping[str, object]) -> Self | None:
        """Narrow a storage row before it can become a typed outcome."""
        engram_id = _uuid_row_value(row, "engram_id")
        revision = row.get("revision")
        source_hash = _string_row_value(row, "source_hash")
        parent_content_hash = _string_row_value(row, "parent_content_hash")
        status = _GENERATION_STATUSES.get(_string_row_value(row, "status") or "")
        pin_state = _PIN_STATES.get(_string_row_value(row, "pin_state") or "")
        if (
            engram_id is None
            or type(revision) is not int
            or revision < 1
            or source_hash is None
            or parent_content_hash is None
            or status is None
            or pin_state is None
        ):
            return None
        return cls(None, engram_id, revision, source_hash, parent_content_hash, status, pin_state)


_GENERATION_STATUSES: dict[str, EngramViewStatus] = {
    "generated": "generated",
    "fidelity_failed": "fidelity_failed",
    "fallback_used": "fallback_used",
    "regenerated": "regenerated",
}
_PIN_STATES: dict[str, EngramViewPinState] = {
    "pin_set": "pin_set",
    "pin_degraded": "pin_degraded",
    "pin_stale": "pin_stale",
    "pin_refreshed": "pin_refreshed",
}
_SERVABLE_VIEW_LIFECYCLES = frozenset(
    {
        ("generated", "pin_set"),
        ("fallback_used", "pin_set"),
        ("regenerated", "pin_refreshed"),
    }
)

_MINIMUM_REDUCTION_PERCENT = 40
_MAXIMUM_REDUCTION_PERCENT = 60


def _string_row_value(row: Mapping[str, object], field: str) -> str | None:
    value = row.get(field)
    return value if isinstance(value, str) else None


def _uuid_row_value(row: Mapping[str, object], field: str) -> UUID | None:
    value = _string_row_value(row, field)
    if value is None:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def is_servable_engram_view(view: EngramViewIndex, record: EngramRecord) -> bool:
    """Admit only a lifecycle-servable View pinned to its authorized parent."""
    return (view.status, view.pin_state) in _SERVABLE_VIEW_LIFECYCLES and view.matches_parent(
        record
    )


def _source_items(markdown: str) -> tuple[str, ...]:
    """Normalize canonical Markdown into stable, non-offset logical items."""
    return tuple(" ".join(item.split()) for item in markdown.split("\n\n") if item.strip())[
        :ENGRAM_VIEW_MAX_LINES
    ]


def _line_token_budget(eligibility: EngramViewReductionEligibility) -> int | None:
    """Apply the fixed 40-60% target only where local reduction is meaningful."""
    if not eligibility.is_eligible:
        return None
    return eligibility.source_tokens // 2


def _line_texts(items: tuple[str, ...], token_budget: int | None) -> tuple[str, ...]:
    """Select deterministic excerpts without changing the canonical Markdown parent."""
    if token_budget is None:
        return tuple(item[:512] for item in items)
    word_items = tuple(item.split() for item in items)
    remaining_words = sum(len(words) for words in word_items)
    remaining_budget = min(token_budget, remaining_words)
    excerpts: list[str] = []
    for words in word_items:
        if not words:
            continue
        minimum_answering_tokens = 2 if len(words) > 1 else 1
        take = min(
            len(words),
            max(minimum_answering_tokens, remaining_budget * len(words) // remaining_words),
        )
        selected = words if take == len(words) else (*words[: take - 1], words[-1])
        excerpts.append(" ".join(selected))
        remaining_budget -= take
        remaining_words -= len(words)
    return tuple(excerpts)


def _view_lines(markdown: str, *, token_budget: int | None) -> tuple[EngramViewLine, ...]:
    """Return stable bounded excerpts reproducible from the canonical parent."""
    occurrences: dict[str, int] = {}
    summarized: list[EngramViewLine] = []
    for item in _line_texts(_source_items(markdown), token_budget) or ("Canonical Engram",):
        digest = hashlib.sha256(item.encode("utf-8")).hexdigest()[:24]
        occurrences[digest] = occurrences.get(digest, 0) + 1
        summarized.append(EngramViewLine(line_id=f"item-{digest}-{occurrences[digest]}", text=item))
    return tuple(summarized)


def _token_reduction_percent(source_tokens: int, payload: str) -> int:
    """Return the deterministic whitespace-token reduction for the persisted payload."""
    return max(0, (source_tokens - len(payload.split())) * 100 // source_tokens)


def _within_reduction_target(reduction_percent: int) -> bool:
    """Check the fixed range required for reduction-eligible canonical content."""
    return _MINIMUM_REDUCTION_PERCENT <= reduction_percent <= _MAXIMUM_REDUCTION_PERCENT


def _structured_rows(
    record: EngramRecord, edge_rows: tuple[StructuredCellEdgeRow, ...]
) -> tuple[StructuredBrainCellRow | StructuredCellEdgeRow, ...]:
    rows: list[StructuredBrainCellRow | StructuredCellEdgeRow] = []
    for receipt in record.provenance.dependencies:
        if len(rows) == 128:
            break
        rows.append(
            StructuredBrainCellRow(
                cell_id=receipt.cell_id,
                content_hash=receipt.content_hash.removeprefix("sha256:"),
            )
        )
    return tuple((*rows, *edge_rows))[:128]


def _json_section(section: StructuredSection, decision: TOONCodecDecision) -> EncodedSection:
    payload = json_dumps(section.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return EncodedSection(
        codec=decision,
        payload=payload,
        content_hash=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        token_count=len(payload.split()),
        source_rows=len(section.rows),
    )


def _encoded_sections(
    record: EngramRecord,
    settings: EngramViewPolicySettings,
    edge_rows: tuple[StructuredCellEdgeRow, ...],
) -> tuple[EncodedSection, ...]:
    rows = _structured_rows(record, edge_rows)
    if not rows:
        return ()
    section = StructuredSection(rows=rows)
    if not settings.structured_codec_enabled:
        return (_json_section(section, "json_disabled"),)
    try:
        encoded = encode_engram_evidence_section(section)
        if decode_engram_evidence_section(encoded) != section:
            return (_json_section(section, "json_round_trip_failed"),)
    except (ValueError, TOONCodecError):
        return (_json_section(section, "json_encode_error"),)
    fallback = _json_section(section, "json_insufficient_savings")
    if len(encoded.payload) * 100 > len(fallback.payload) * (
        100 - settings.minimum_savings_percent
    ):
        return (fallback,)
    return (encoded,)


def generate_engram_view(
    record: EngramRecord,
    settings: EngramViewPolicySettings,
    *,
    edge_rows: tuple[StructuredCellEdgeRow, ...] = (),
) -> EngramViewGeneration:
    """Generate a typed result after canonical persistence, never before it."""
    if (
        not settings.enabled
        or record.redaction_status != "not_redacted"
        or not record.eligibility.eligible
        or len(record.provenance.dependencies) > 128
    ):
        return EngramViewGeneration.unavailable(record)
    sections = _encoded_sections(record, settings, edge_rows)[: settings.max_sections]
    eligibility = EngramViewReductionEligibility.from_markdown(record.markdown)
    source_tokens = eligibility.source_tokens
    lines = _view_lines(record.markdown, token_budget=_line_token_budget(eligibility))
    payload = json_dumps(
        {
            "engram_id": str(record.engram_id),
            "revision": record.revision,
            "source_hash": record.source_hash,
            "parent_content_hash": record.content_hash,
            "lines": [line.model_dump(mode="json") for line in lines],
            "sections": [section.model_dump(mode="json") for section in sections],
            "references": [reference.model_dump(mode="json") for reference in record.evidence_refs],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    if len(payload.encode("utf-8")) > settings.max_index_bytes:
        return EngramViewGeneration.unavailable(record)
    token_reduction_percent = (
        _token_reduction_percent(source_tokens, payload) if source_tokens else 0
    )
    if eligibility.is_eligible and not _within_reduction_target(token_reduction_percent):
        return EngramViewGeneration.unavailable(record)
    codec_decision: TOONCodecDecision = "json_disabled"
    for section in sections:
        codec_decision = section.codec
        break
    view = EngramViewIndex(
        engram_id=record.engram_id,
        revision=record.revision,
        source_hash=record.source_hash,
        parent_content_hash=record.content_hash,
        content_hash="0" * 64,
        prompt_cache_metadata=EngramViewPromptCacheMetadata.from_parent(record),
        lines=lines,
        sections=sections,
        references=record.evidence_refs,
        token_estimate=len(payload.split()),
        token_reduction_percent=token_reduction_percent,
        codec_decision=codec_decision,
        status=(
            "fallback_used"
            if settings.structured_codec_enabled and sections and codec_decision != "toon"
            else "generated"
        ),
        pin_state="pin_set",
    )
    if not markdown_fidelity_canary(
        record, view, max_fidelity_delta=settings.max_fidelity_delta
    ) or any(view.bound_section(reference) is None for reference in view.references):
        return EngramViewGeneration.unavailable(record)
    view = view.model_copy(update={"content_hash": view.canonical_digest()})
    return EngramViewGeneration.from_view(view)


def build_engram_view(
    record: EngramRecord,
    settings: EngramViewPolicySettings,
    *,
    edge_rows: tuple[StructuredCellEdgeRow, ...] = (),
) -> EngramViewIndex | None:
    """Build a View for legacy local callers from the typed generation result."""
    return generate_engram_view(record, settings, edge_rows=edge_rows).view


__all__ = (
    "EngramViewGeneration",
    "EngramViewPolicySettings",
    "build_engram_view",
    "generate_engram_view",
)
