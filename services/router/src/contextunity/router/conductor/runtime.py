"""Runtime CheapestViable entry points (extract + LLM nodes)."""

from __future__ import annotations

from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.types import JsonDict

from contextunity.router.cortex.types import RegisteredProjectConfig

from .catalog import ModelCatalogError, load_model_catalog
from .evidence import SynapseQueryClient, load_model_q_evidence
from .resolve import ResolvedConductorPolicy, resolve_conductor_policy
from .selection import select_cheapest_viable
from .types import (
    FallbackReason,
    FederatedBindingContext,
    ModelSelectionRequest,
    ModelSelectionResult,
)

logger = get_contextunit_logger(__name__)

_runtime_alarm_counts: dict[str, int] = {}


def clear_conductor_runtime_metrics() -> None:
    """Reset in-process conductor runtime alarm counters (tests)."""
    _runtime_alarm_counts.clear()


def conductor_runtime_metrics() -> dict[str, int]:
    """Return in-process conductor runtime alarm counters."""
    return dict(_runtime_alarm_counts)


def _record_runtime_alarm(name: str) -> None:
    _runtime_alarm_counts[name] = _runtime_alarm_counts.get(name, 0) + 1


def record_conductor_runtime_alarm(name: str) -> None:
    """Increment a conductor runtime alarm counter from integration call sites."""
    _record_runtime_alarm(name)


def _catalog_file(path: str | None) -> Path | None:
    if not path:
        return None
    p = Path(path)
    return p if p.is_file() else None


def _gate_result(
    *,
    status: str,
    selected_model: str | None,
    reason: FallbackReason,
    task_type: str,
    tenant_id: str,
    node_role: str,
    federated_binding: FederatedBindingContext | None,
) -> ModelSelectionResult:
    """Build a gate-level selected/rejected result (no candidate scoring)."""
    selected = status == "selected" and selected_model is not None
    return ModelSelectionResult(
        status="selected" if selected else "rejected",
        selected_model=selected_model if selected else None,
        estimated_cost_usd=None,
        reason=reason,
        candidates=(),
        q_value_evidence=(),
        fallback_reason=None if reason == "cost_aware_disabled" and selected else reason,
        task_type=task_type,
        tenant_id=tenant_id,
        node_role=node_role,
        federated_binding=federated_binding,
        event_type="router.model.selected" if selected else "router.model.rejected",
    )


def ensure_conductor_catalog_ready(
    *,
    cost_aware_enabled: bool,
    models_catalog_path: str | None,
) -> None:
    """Startup / config-load gate: cost_aware requires a loadable catalog.

    Raises:
        ModelCatalogError: when cost_aware is on and catalog path is missing
            or the file fails allowlist/schema validation.
    """
    if not cost_aware_enabled:
        return
    path = (models_catalog_path or "").strip()
    if not path:
        raise ModelCatalogError(
            "conductor.cost_aware_enabled requires conductor.models_catalog_path"
        )
    load_model_catalog(path)


async def select_model_runtime(
    *,
    tenant_id: str,
    task_type: str,
    node_role: str,
    project_config: RegisteredProjectConfig | None = None,
    brain_client: SynapseQueryClient | None = None,
    pinned_model: str | None = None,
    default_safe_model: str | None = None,
    max_cost_usd: float | None = None,
    input_tokens_estimate: int | None = None,
    output_tokens_estimate: int | None = None,
    scope_path: str | None = None,
    federated_binding: FederatedBindingContext | None = None,
    require_catalog_for_static: bool = False,
) -> tuple[str | None, ModelSelectionResult | None, ResolvedConductorPolicy]:
    """Full runtime selection: gate + C0∪C1 + catalog + optional Brain Q.

    When cost-aware is off, ordinary callers return ``default_safe_model``.
    Budget-sensitive callers set ``require_catalog_for_static`` so even a
    static model is checked as a catalog pin before execution.

    When cost_aware is on and the catalog is missing or unloadable, **rejects**
    (fail-closed) — never soft-selects a static model.
    """
    conductor = resolve_conductor_policy(project_config=project_config)
    static_model = (default_safe_model or conductor.default_safe_model or "").strip() or None
    explicit_pin = (pinned_model or conductor.pinned_model or "").strip() or None

    if not conductor.cost_aware_enabled and not require_catalog_for_static:
        disabled = ModelSelectionResult(
            status="selected" if static_model else "rejected",
            selected_model=static_model,
            estimated_cost_usd=None,
            reason="cost_aware_disabled",
            candidates=(),
            q_value_evidence=(),
            fallback_reason=None,
            task_type=task_type,
            tenant_id=tenant_id,
            node_role=node_role,
            federated_binding=federated_binding,
            event_type=("router.model.selected" if static_model else "router.model.rejected"),
        )
        return static_model, disabled, conductor

    catalog_path = _catalog_file(conductor.models_catalog_path)
    if catalog_path is None:
        _record_runtime_alarm("catalog_missing")
        logger.warning(
            "conductor: cost_aware_enabled but models catalog missing path=%r; rejecting",
            conductor.models_catalog_path,
        )
        missing = _gate_result(
            status="rejected",
            selected_model=None,
            reason="catalog_missing",
            task_type=task_type,
            tenant_id=tenant_id,
            node_role=node_role,
            federated_binding=federated_binding,
        )
        return None, missing, conductor

    try:
        catalog = load_model_catalog(catalog_path)
    except ModelCatalogError as exc:
        _record_runtime_alarm("catalog_load_failed")
        logger.warning(
            "conductor: catalog load failed path=%s err=%s; rejecting",
            catalog_path,
            exc,
        )
        failed = _gate_result(
            status="rejected",
            selected_model=None,
            reason="catalog_missing",
            task_type=task_type,
            tenant_id=tenant_id,
            node_role=node_role,
            federated_binding=federated_binding,
        )
        return None, failed, conductor

    synapses: list[JsonDict] = []
    if brain_client is not None:
        try:
            synapses = await load_model_q_evidence(
                brain_client,
                tenant_id=tenant_id,
                task_type=task_type,
                node_role=node_role,
                scope_path=scope_path,
                limit=25,
            )
        except (OSError, TimeoutError, ConnectionError, RuntimeError, ContextUnityError) as exc:
            # Q is optional evidence; selection continues on quality floors.
            _record_runtime_alarm("query_synapses_failed")
            logger.warning(
                "conductor: query_synapses failed for task=%s err=%s; selecting without Q",
                task_type,
                str(exc),
                exc_info=True,
            )

    budget = max_cost_usd
    if conductor.max_cost_usd is not None:
        budget = conductor.max_cost_usd if budget is None else min(budget, conductor.max_cost_usd)

    in_tok = (
        input_tokens_estimate
        if input_tokens_estimate is not None and input_tokens_estimate >= 1
        else conductor.input_tokens_estimate
    )
    out_tok = (
        output_tokens_estimate
        if output_tokens_estimate is not None and output_tokens_estimate >= 1
        else conductor.output_tokens_estimate
    )

    result = select_cheapest_viable(
        ModelSelectionRequest(
            tenant_id=tenant_id,
            task_type=task_type,
            node_role=node_role,
            scope_path=scope_path,
            quality_threshold=conductor.quality_threshold,
            max_cost_usd=budget,
            pinned_model=(
                explicit_pin
                or (
                    static_model
                    if require_catalog_for_static and not conductor.cost_aware_enabled
                    else None
                )
            ),
            default_safe_model=static_model,
            input_tokens_estimate=in_tok,
            output_tokens_estimate=out_tok,
            federated_binding=federated_binding,
        ),
        catalog=catalog,
        synapses=synapses,
    )
    return result.selected_model, result, conductor


__all__ = [
    "clear_conductor_runtime_metrics",
    "conductor_runtime_metrics",
    "ensure_conductor_catalog_ready",
    "record_conductor_runtime_alarm",
    "select_model_runtime",
]
