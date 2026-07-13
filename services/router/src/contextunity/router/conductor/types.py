"""Typed request/result contracts for RouterConductor CheapestViable selection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from contextunity.core.types import JsonDict

SelectionStatus = Literal["selected", "rejected"]
FallbackReason = Literal[
    "cheapest_viable",
    "manifest_pinned",
    "insufficient_evidence",
    "insufficient_evidence_or_budget",
    "quality_floor_fallback",
    "budget_exhausted",
    "context_limit_exceeded",
    "pinned_model_not_allowed",
    "pinned_model_budget_exceeded",
    "pinned_model_context_exceeded",
    "no_candidates",
    "cost_aware_disabled",
    "catalog_missing",
]


@dataclass(frozen=True)
class FederatedBindingContext:
    """Graph-scoped federated tool binding metadata (does not rank models)."""

    binding: str
    graph_id: str
    node_id: str
    graph_scoped: bool = True
    tool_result: JsonDict = field(default_factory=dict)


@dataclass(frozen=True)
class ModelSelectionRequest:
    """Inputs for one CheapestViable selection decision."""

    tenant_id: str
    task_type: str
    node_role: str
    scope_path: str | None = None
    input_tokens_estimate: int = 500
    output_tokens_estimate: int = 200
    quality_threshold: float = 0.7
    max_cost_usd: float | None = None
    pinned_model: str | None = None
    default_safe_model: str | None = None
    federated_binding: FederatedBindingContext | None = None


@dataclass(frozen=True)
class ModelCandidateScore:
    """One catalog row evaluated during selection."""

    model_id: str
    estimated_cost_usd: float
    predicted_quality: float
    has_q_evidence: bool
    context_limit: int
    fits_context: bool
    q_value_evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelSelectionResult:
    """Outcome of CheapestViable (selected or rejected)."""

    status: SelectionStatus
    selected_model: str | None
    estimated_cost_usd: float | None
    reason: FallbackReason
    candidates: tuple[ModelCandidateScore, ...]
    q_value_evidence: tuple[str, ...]
    fallback_reason: str | None
    task_type: str
    tenant_id: str
    node_role: str
    federated_binding: FederatedBindingContext | None = None
    event_type: str = "router.model.selected"
    ignored_q_evidence_count: int = 0

    def to_metadata(self) -> JsonDict:
        """Serialize selection metadata for ContextUnit / typed events."""
        from contextunity.core.types import JsonValue

        candidates: list[JsonValue] = [
            {
                "model_id": c.model_id,
                "estimated_cost_usd": c.estimated_cost_usd,
                "predicted_quality": c.predicted_quality,
                "has_q_evidence": c.has_q_evidence,
                "context_limit": c.context_limit,
                "fits_context": c.fits_context,
                "q_value_evidence": list(c.q_value_evidence),
            }
            for c in self.candidates
        ]
        payload: JsonDict = {
            "event_type": (
                self.event_type if self.status == "selected" else "router.model.rejected"
            ),
            "status": self.status,
            "task_type": self.task_type,
            "tenant_id": self.tenant_id,
            "node_role": self.node_role,
            "selected_model": self.selected_model,
            "estimated_cost_usd": self.estimated_cost_usd,
            "reason": self.reason,
            "candidates": candidates,
            "q_value_evidence": list(self.q_value_evidence),
            "fallback_reason": self.fallback_reason,
            "ignored_q_evidence_count": self.ignored_q_evidence_count,
        }
        if self.federated_binding is not None:
            fed: JsonDict = {
                "binding": self.federated_binding.binding,
                "graph_id": self.federated_binding.graph_id,
                "node_id": self.federated_binding.node_id,
                "graph_scoped": self.federated_binding.graph_scoped,
                "tool_result": dict(self.federated_binding.tool_result),
            }
            payload["federated_binding"] = fed
        return payload


__all__ = [
    "FederatedBindingContext",
    "FallbackReason",
    "ModelCandidateScore",
    "ModelSelectionRequest",
    "ModelSelectionResult",
    "SelectionStatus",
]
