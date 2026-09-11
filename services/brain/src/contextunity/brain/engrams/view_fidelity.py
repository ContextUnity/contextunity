"""Independent canonical-Markdown fidelity and reduction rules for Engram Views."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.engram_view import ENGRAM_VIEW_MAX_LINES, EngramViewIndex, EngramViewLine
from contextunity.core.engrams import EngramRecord


@dataclass(frozen=True)
class EngramViewGoldenAnswer:
    """One Markdown-derived question, answer, and evidence vocabulary."""

    question: str
    answer: str
    evidence: frozenset[str]


@dataclass(frozen=True)
class EngramViewReductionEligibility:
    """Brain-local eligibility for deterministic View reduction admission."""

    source_tokens: int
    is_eligible: bool

    minimum_source_tokens = 512

    @classmethod
    def from_markdown(cls, markdown: str) -> EngramViewReductionEligibility:
        """Classify canonical Markdown without consulting a rendered View."""
        source_tokens = len(markdown.split())
        return cls(source_tokens, source_tokens >= cls.minimum_source_tokens)


def golden_answers(markdown: str) -> tuple[EngramViewGoldenAnswer, ...]:
    """Derive bounded canonical question/answer pairs without rendering excerpts."""
    answers: list[EngramViewGoldenAnswer] = []
    for item in markdown.split("\n\n"):
        tokens = tuple(item.split())
        if not tokens:
            continue
        answers.append(
            EngramViewGoldenAnswer(
                question=tokens[0], answer=tokens[-1], evidence=frozenset(tokens)
            )
        )
        if len(answers) == ENGRAM_VIEW_MAX_LINES:
            break
    return tuple(answers)


def fidelity_delta(record: EngramRecord, lines: tuple[EngramViewLine, ...]) -> int:
    """Count Markdown questions whose rendered answer or evidence is invalid."""
    answers = golden_answers(record.markdown)
    delta = abs(len(lines) - len(answers))
    for answer, line in zip(answers, lines, strict=False):
        tokens = tuple(token for token in line.text.split() if token != "…")
        if (
            not tokens
            or tokens[0] != answer.question
            or answer.answer not in tokens
            or not set(tokens).issubset(answer.evidence)
        ):
            delta += 1
    return delta


def fidelity_canary(
    record: EngramRecord, view: EngramViewIndex, *, max_fidelity_delta: int
) -> bool:
    """Require parent pins and independently-derived Markdown answers at admission."""
    return view.matches_parent(record) and fidelity_delta(record, view.lines) <= max_fidelity_delta


__all__ = (
    "EngramViewGoldenAnswer",
    "EngramViewReductionEligibility",
    "fidelity_canary",
    "fidelity_delta",
    "golden_answers",
)
