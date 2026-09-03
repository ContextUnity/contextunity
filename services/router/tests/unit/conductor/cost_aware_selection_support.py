"""Shared fixtures and helpers for cost-aware conductor selection tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest

from contextunity.router.conductor import (
    FederatedBindingContext,
    ModelCatalogEntry,
    ModelSelectionRequest,
    clear_model_catalog_cache,
    load_model_catalog,
)

# services/router/tests/unit/conductor → repo root is parents[5]
_REPO_ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "phase3"
CATALOG_PATH = FIXTURE_DIR / "models.yml"


@pytest.fixture(autouse=True)
def reset_catalog_and_config() -> Generator[None, None, None]:
    from contextunity.router.core.config import reset_core_config

    clear_model_catalog_cache()
    reset_core_config()
    yield
    clear_model_catalog_cache()
    reset_core_config()


@pytest.fixture(scope="module")
def catalog() -> list[ModelCatalogEntry]:
    return load_model_catalog(CATALOG_PATH)


def q_evidence(
    model_id: str,
    q: float,
    *,
    synapse_id: str | None = None,
) -> dict[str, object]:
    return {
        "id": synapse_id or f"syn-{model_id}-{q}",
        "q_composite": q,
        "action_data": {"model_id": model_id},
        "metadata": {"model_id": model_id},
        "node_role": "worker",
        "action_type": "memory_extract",
        "scope_path": "acme_backend.fixture.worker",
    }


def selection_request(
    *,
    tenant_id: str = "acme_backend",
    task_type: str = "memory_extract",
    node_role: str = "worker",
    scope_path: str | None = "acme_backend.fixture.worker",
    quality_threshold: float = 0.7,
    max_cost_usd: float | None = 0.01,
    pinned_model: str | None = None,
    default_safe_model: str | None = "mock/balanced",
    federated_binding: FederatedBindingContext | None = None,
    input_tokens_estimate: int = 500,
    output_tokens_estimate: int = 200,
) -> ModelSelectionRequest:
    return ModelSelectionRequest(
        tenant_id=tenant_id,
        task_type=task_type,
        node_role=node_role,
        scope_path=scope_path,
        quality_threshold=quality_threshold,
        max_cost_usd=max_cost_usd,
        pinned_model=pinned_model,
        default_safe_model=default_safe_model,
        federated_binding=federated_binding,
        input_tokens_estimate=input_tokens_estimate,
        output_tokens_estimate=output_tokens_estimate,
    )
