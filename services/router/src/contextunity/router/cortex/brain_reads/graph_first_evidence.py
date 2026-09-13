"""Router-only graph-first trace evidence with the closed Core explanation."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.sdk.types import GraphFirstRetrievalExplanationWire

from contextunity.router.modules.observability.run_evidence import BrainReadEvidence


@dataclass(frozen=True, slots=True, kw_only=True)
class GraphFirstBrainReadEvidence(BrainReadEvidence):
    """A graph-first read whose trace carries no content or evidence references."""

    retrieval_explanation: GraphFirstRetrievalExplanationWire

    def __post_init__(self) -> None:
        BrainReadEvidence.__post_init__(self)
        if self.query_kind != "graph_first":
            raise ValueError("graph-first evidence requires the graph_first query kind")


__all__ = ("GraphFirstBrainReadEvidence",)
