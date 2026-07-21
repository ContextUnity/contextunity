"""Shared fixtures and helpers for RouterConductor fail-closed tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.router.conductor import (
    ModelCatalogEntry,
    ModelSelectionRequest,
    clear_conductor_runtime_metrics,
    clear_model_catalog_cache,
    load_model_catalog,
)
from contextunity.router.core.config import reset_core_config

_REPO_ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "phase3"
CATALOG_PATH = FIXTURE_DIR / "models.yml"


@pytest.fixture(autouse=True)
def _clear() -> None:
    clear_model_catalog_cache()
    clear_conductor_runtime_metrics()
    reset_core_config()
    yield
    clear_model_catalog_cache()
    clear_conductor_runtime_metrics()
    reset_core_config()


@pytest.fixture
def catalog() -> list[ModelCatalogEntry]:
    return load_model_catalog(CATALOG_PATH)


def _req(
    *,
    tenant_id: str = "acme_backend",
    task_type: str = "memory_extract",
    node_role: str = "worker",
    quality_threshold: float = 0.7,
    max_cost_usd: float | None = 0.01,
    default_safe_model: str | None = "mock/balanced",
    pinned_model: str | None = None,
    input_tokens_estimate: int = 500,
    output_tokens_estimate: int = 200,
) -> ModelSelectionRequest:
    return ModelSelectionRequest(
        tenant_id=tenant_id,
        task_type=task_type,
        node_role=node_role,
        quality_threshold=quality_threshold,
        max_cost_usd=max_cost_usd,
        default_safe_model=default_safe_model,
        pinned_model=pinned_model,
        input_tokens_estimate=input_tokens_estimate,
        output_tokens_estimate=output_tokens_estimate,
    )


def _q(model_id: str, q: float) -> dict[str, object]:
    return {
        "id": f"syn-{model_id}-{q}",
        "q_composite": q,
        "action_data": {"model_id": model_id},
        "metadata": {},
    }


def _entry(
    model_id: str,
    *,
    input_cost: float = 0.001,
    output_cost: float = 0.002,
    context_limit: int = 8000,
    quality_floor: float = 0.75,
    tenants: frozenset[str] = frozenset({"*"}),
) -> ModelCatalogEntry:
    return ModelCatalogEntry(
        model_id=model_id,
        provider="mock",
        input_cost_per_1k=input_cost,
        output_cost_per_1k=output_cost,
        latency_class="low",
        context_limit=context_limit,
        quality_floor=quality_floor,
        allowed_tenants=tenants,
        allowed_features=frozenset({"*"}),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )
