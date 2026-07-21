"""RouterConductor — cost-aware model selection (Phase 3 M05).

Runtime path: :func:`select_model_runtime` (C0∪C1 resolve, catalog, BrainSynapse Q).
Pure policy: :func:`select_cheapest_viable`. Catalog: versioned ``models.yml``.
"""

from __future__ import annotations

from .catalog import (
    ModelCatalogEntry,
    ModelCatalogError,
    clear_model_catalog_cache,
    estimate_cost_usd,
    find_model,
    load_model_catalog,
    tenant_allowed,
)
from .evidence import load_model_q_evidence, synapses_to_evidence
from .federated import (
    federated_binding_from_state,
    federated_binding_state_update,
)
from .resolve import ResolvedConductorPolicy, resolve_conductor_policy
from .runtime import (
    clear_conductor_runtime_metrics,
    conductor_runtime_metrics,
    ensure_conductor_catalog_ready,
    record_conductor_runtime_alarm,
    select_model_runtime,
)
from .selection import select_cheapest_viable
from .taxonomy import TASK_CAPABILITIES, capabilities_for_task, catalog_allows_task
from .types import (
    FallbackReason,
    FederatedBindingContext,
    ModelCandidateScore,
    ModelSelectionRequest,
    ModelSelectionResult,
)

__all__ = [
    "TASK_CAPABILITIES",
    "FederatedBindingContext",
    "FallbackReason",
    "ModelCandidateScore",
    "ModelCatalogEntry",
    "ModelCatalogError",
    "ModelSelectionRequest",
    "ModelSelectionResult",
    "ResolvedConductorPolicy",
    "capabilities_for_task",
    "catalog_allows_task",
    "clear_model_catalog_cache",
    "clear_conductor_runtime_metrics",
    "ensure_conductor_catalog_ready",
    "conductor_runtime_metrics",
    "record_conductor_runtime_alarm",
    "estimate_cost_usd",
    "federated_binding_from_state",
    "federated_binding_state_update",
    "find_model",
    "load_model_catalog",
    "load_model_q_evidence",
    "resolve_conductor_policy",
    "select_cheapest_viable",
    "select_model_runtime",
    "synapses_to_evidence",
    "tenant_allowed",
]
