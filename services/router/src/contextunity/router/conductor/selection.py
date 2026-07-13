"""CheapestViable model selection (Phase 3 M05 / RouterConductor)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from .catalog import (
    ModelCatalogEntry,
    estimate_cost_usd,
    find_model,
    tenant_allowed,
)
from .quality import (
    SynapseQEvidence,
    model_id_from_evidence,
    model_quality_from_synapses,
)
from .taxonomy import catalog_allows_task
from .types import (
    FallbackReason,
    ModelCandidateScore,
    ModelSelectionRequest,
    ModelSelectionResult,
)


def _tenant_id_ok(tenant_id: object) -> bool:
    """True when tenant_id is a non-empty string (runtime defense for bad callers)."""
    return isinstance(tenant_id, str) and bool(tenant_id.strip())


def _policy_candidates(
    catalog: list[ModelCatalogEntry],
    req: ModelSelectionRequest,
) -> list[ModelCatalogEntry]:
    out: list[ModelCatalogEntry] = []
    for entry in catalog:
        if not tenant_allowed(entry, req.tenant_id):
            continue
        if not catalog_allows_task(entry, req.task_type):
            continue
        out.append(entry)
    return out


def _default_safe(
    candidates: list[ModelCatalogEntry],
    preferred: str | None,
) -> ModelCatalogEntry | None:
    """Pick a safe fallback model when CheapestViable has no viable row.

    Priority:
    1. ``preferred`` (``default_safe_model``) if present in ``candidates``
    2. Cheapest among ``policy_class == "standard"`` candidates
    3. Cheapest among all remaining candidates (when no standard rows exist)
    4. ``None`` if the candidate list is empty
    """
    if preferred:
        pinned = find_model(candidates, preferred)
        if pinned is not None:
            return pinned
    standard = [c for c in candidates if c.policy_class == "standard"]
    pool = standard or candidates
    if not pool:
        return None
    return sorted(pool, key=lambda e: (e.input_cost_per_1k + e.output_cost_per_1k, e.model_id))[0]


def _passes_selection_gates(
    score: ModelCandidateScore,
    *,
    quality_threshold: float,
    budget: float,
) -> bool:
    """Single place for context + quality + budget gates (uses precomputed score fields)."""
    return (
        score.fits_context
        and score.predicted_quality >= quality_threshold
        and score.estimated_cost_usd <= budget
    )


def _score_for_model(
    scores: tuple[ModelCandidateScore, ...],
    model_id: str,
) -> ModelCandidateScore:
    return next(s for s in scores if s.model_id == model_id)


def _select_safe_or_reject(
    safe: ModelCatalogEntry,
    *,
    req: ModelSelectionRequest,
    scores: tuple[ModelCandidateScore, ...],
    budget: float,
    ignored_q_evidence_count: int,
    reason: FallbackReason,
) -> ModelSelectionResult:
    """Apply context/budget gates to a default-safe pick (shared by both fallback branches)."""
    safe_score = _score_for_model(scores, safe.model_id)
    if not safe_score.fits_context:
        return _rejected(
            "context_limit_exceeded",
            req=req,
            candidates=scores,
            ignored_q_evidence_count=ignored_q_evidence_count,
        )
    if safe_score.estimated_cost_usd > budget:
        return _rejected(
            "budget_exhausted",
            req=req,
            candidates=scores,
            ignored_q_evidence_count=ignored_q_evidence_count,
        )
    return _selected(
        safe,
        req=req,
        reason=reason,
        candidates=scores,
        q_value_evidence=(),
        fallback_reason=reason,
        ignored_q_evidence_count=ignored_q_evidence_count,
    )


def _score_row(
    entry: ModelCatalogEntry,
    req: ModelSelectionRequest,
    synapses: Sequence[Mapping[str, object] | SynapseQEvidence],
) -> ModelCandidateScore:
    cost = estimate_cost_usd(
        entry,
        input_tokens=req.input_tokens_estimate,
        output_tokens=req.output_tokens_estimate,
    )
    # quality_floor is catalog metadata used when this model has no Q rows —
    # not invented synapse history (has_q_evidence stays False without rows).
    quality, evidence_ids, has_q = model_quality_from_synapses(
        synapses, entry.model_id, default=entry.quality_floor
    )
    return ModelCandidateScore(
        model_id=entry.model_id,
        estimated_cost_usd=cost,
        predicted_quality=quality,
        has_q_evidence=has_q,
        context_limit=entry.context_limit,
        fits_context=(req.input_tokens_estimate + req.output_tokens_estimate)
        <= entry.context_limit,
        q_value_evidence=evidence_ids,
    )


def _selected(
    entry: ModelCatalogEntry,
    *,
    req: ModelSelectionRequest,
    reason: FallbackReason,
    candidates: tuple[ModelCandidateScore, ...],
    q_value_evidence: tuple[str, ...],
    fallback_reason: str | None,
    ignored_q_evidence_count: int,
) -> ModelSelectionResult:
    # Prefer precomputed score cost when present (avoids re-estimating).
    scored = next((s for s in candidates if s.model_id == entry.model_id), None)
    cost = (
        scored.estimated_cost_usd
        if scored is not None
        else estimate_cost_usd(
            entry,
            input_tokens=req.input_tokens_estimate,
            output_tokens=req.output_tokens_estimate,
        )
    )
    return ModelSelectionResult(
        status="selected",
        selected_model=entry.model_id,
        estimated_cost_usd=cost,
        reason=reason,
        candidates=candidates,
        q_value_evidence=q_value_evidence,
        fallback_reason=fallback_reason,
        task_type=req.task_type,
        tenant_id=req.tenant_id,
        node_role=req.node_role,
        federated_binding=req.federated_binding,
        ignored_q_evidence_count=ignored_q_evidence_count,
    )


def _rejected(
    reason: FallbackReason,
    *,
    req: ModelSelectionRequest,
    candidates: tuple[ModelCandidateScore, ...] = (),
    ignored_q_evidence_count: int = 0,
) -> ModelSelectionResult:
    return ModelSelectionResult(
        status="rejected",
        selected_model=None,
        estimated_cost_usd=None,
        reason=reason,
        candidates=candidates,
        q_value_evidence=(),
        fallback_reason=reason,
        task_type=req.task_type,
        tenant_id=req.tenant_id,
        node_role=req.node_role,
        federated_binding=req.federated_binding,
        event_type="router.model.rejected",
        ignored_q_evidence_count=ignored_q_evidence_count,
    )


def _ignored_q_evidence_count(
    synapses: Sequence[Mapping[str, object] | SynapseQEvidence],
    candidates: tuple[ModelCandidateScore, ...],
) -> int:
    candidate_ids = {candidate.model_id for candidate in candidates}
    count = 0
    for row in synapses:
        mid = model_id_from_evidence(row)
        if mid and mid not in candidate_ids:
            count += 1
    return count


def select_cheapest_viable(
    req: ModelSelectionRequest,
    *,
    catalog: list[ModelCatalogEntry],
    synapses: Sequence[Mapping[str, object] | SynapseQEvidence] = (),
) -> ModelSelectionResult:
    """Choose the cheapest catalog model that meets quality, budget, and policy.

    Algorithm (phase-03 §3.5 / §design CheapestViable)::

        choose cheapest model where predicted_quality >= threshold
        and expected_cost <= graph/node budget
        and policy allows model for tenant/task

    Manifest pins are authoritative when present and within budget.

    Quality floors (catalog metadata):
    - With no Q rows for a model, ``predicted_quality = quality_floor`` and
      ``has_q_evidence=False`` (honest — not fake synapse history).
    - When **no** model has Q evidence: use ``default_safe`` with typed
      ``insufficient_evidence``. A catalog quality floor is policy metadata,
      not a substitute for learned evidence.
    - When **some** models have Q: floors still score models without Q so
      they can enter the viable set if the floor meets the threshold.
    """
    # Fail closed on missing/non-string tenant (no silent ``*`` match, no TypeError).
    if not _tenant_id_ok(req.tenant_id):
        req = replace(req, tenant_id="")

    candidates = _policy_candidates(catalog, req)
    scores = tuple(_score_row(e, req, synapses) for e in candidates)
    ignored_q = _ignored_q_evidence_count(synapses, scores)
    budget = req.max_cost_usd if req.max_cost_usd is not None else float("inf")

    if req.pinned_model:
        # Pins are authoritative: policy/budget rejection beats empty-candidate fallthrough.
        pinned = find_model(candidates, req.pinned_model)
        if pinned is None:
            # Unknown pin or policy-blocked pin — same fail-closed reason.
            return _rejected(
                "pinned_model_not_allowed",
                req=req,
                candidates=scores,
                ignored_q_evidence_count=ignored_q,
            )
        pin_score = next(s for s in scores if s.model_id == pinned.model_id)
        if pin_score.estimated_cost_usd <= budget:
            if not pin_score.fits_context:
                return _rejected(
                    "pinned_model_context_exceeded",
                    req=req,
                    candidates=scores,
                    ignored_q_evidence_count=ignored_q,
                )
            return _selected(
                pinned,
                req=req,
                reason="manifest_pinned",
                candidates=scores,
                q_value_evidence=pin_score.q_value_evidence,
                fallback_reason=None,
                ignored_q_evidence_count=ignored_q,
            )
        return _rejected(
            "pinned_model_budget_exceeded",
            req=req,
            candidates=scores,
            ignored_q_evidence_count=ignored_q,
        )

    if not candidates:
        return _rejected(
            "no_candidates", req=req, candidates=scores, ignored_q_evidence_count=ignored_q
        )

    any_q_evidence = any(s.has_q_evidence for s in scores)
    if not any_q_evidence:
        # Catalog floors constrain unproven rows but are not learned Q evidence.
        # Without Q, keep the operator/project-selected safe model authoritative.
        safe = _default_safe(candidates, req.default_safe_model)
        if safe is None:
            return _rejected(
                "insufficient_evidence",
                req=req,
                candidates=scores,
                ignored_q_evidence_count=ignored_q,
            )
        return _select_safe_or_reject(
            safe,
            req=req,
            scores=scores,
            budget=budget,
            ignored_q_evidence_count=ignored_q,
            reason="insufficient_evidence",
        )

    viable: list[tuple[float, float, ModelCatalogEntry, ModelCandidateScore]] = []
    for entry, score in zip(candidates, scores, strict=True):
        if not _passes_selection_gates(
            score, quality_threshold=req.quality_threshold, budget=budget
        ):
            continue
        # Sort key: cost asc, then -quality (higher quality preferred on ties)
        viable.append((score.estimated_cost_usd, -score.predicted_quality, entry, score))

    if not viable:
        safe = _default_safe(candidates, req.default_safe_model)
        if safe is None:
            return _rejected(
                "budget_exhausted",
                req=req,
                candidates=scores,
                ignored_q_evidence_count=ignored_q,
            )
        # Prefer typed budget reason when every row is over budget but Q exists.
        all_over_budget = all(s.estimated_cost_usd > budget for s in scores)
        reason: FallbackReason = (
            "budget_exhausted" if all_over_budget else "insufficient_evidence_or_budget"
        )
        return _select_safe_or_reject(
            safe,
            req=req,
            scores=scores,
            budget=budget,
            ignored_q_evidence_count=ignored_q,
            reason=reason,
        )

    viable.sort(key=lambda row: (row[0], row[1], row[2].model_id))
    _cost, _neg_q, best, best_score = viable[0]
    return _selected(
        best,
        req=req,
        reason="cheapest_viable",
        candidates=scores,
        q_value_evidence=best_score.q_value_evidence,
        fallback_reason=None,
        ignored_q_evidence_count=ignored_q,
    )


__all__ = [
    "SynapseQEvidence",
    "model_quality_from_synapses",
    "select_cheapest_viable",
]
