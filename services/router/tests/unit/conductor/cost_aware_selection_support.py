"""Shared fixtures and helpers for cost-aware conductor selection tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.conductor import (
    FederatedBindingContext,
    ModelSelectionRequest,
    clear_model_catalog_cache,
    load_model_catalog,
)

# services/router/tests/unit/conductor → repo root is parents[5]
_REPO_ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "phase3"
CATALOG_PATH = FIXTURE_DIR / "models.yml"
PHASE2_SYNAPSES = _REPO_ROOT / "tests" / "fixtures" / "phase2" / "synapses_seed_42.json"


def _load_json_list(path: Path) -> list[JsonDict]:
    raw = json_loads(path.read_text())
    if not isinstance(raw, list):
        raise ValueError(f"expected list fixture at {path}")
    out: list[JsonDict] = []
    for row in raw:
        if is_json_dict(row):
            out.append(row)
    return out


def _load_phase3_m05_fixtures() -> JsonDict:
    """Load M05-relevant phase3 fixtures via the shared seed paths."""
    fed = _load_json_list(FIXTURE_DIR / "federated_bindings_seed_43.json")
    faults = _load_json_list(FIXTURE_DIR / "faults_seed_43.json")
    synapses_raw = json_loads(PHASE2_SYNAPSES.read_text())
    if not is_json_dict(synapses_raw):
        raise ValueError("invalid phase2 synapses fixture")
    return {
        "federated_bindings": fed,
        "faults": faults,
        "synapses": synapses_raw,
        "models_yml": (FIXTURE_DIR / "models.yml").read_text(),
    }


@pytest.fixture(autouse=True)
def _clear_catalog_and_config() -> None:
    from contextunity.router.core.config import reset_core_config

    clear_model_catalog_cache()
    reset_core_config()
    yield
    clear_model_catalog_cache()
    reset_core_config()


@pytest.fixture(scope="module")
def catalog():
    return load_model_catalog(CATALOG_PATH)


@pytest.fixture(scope="module")
def fixtures() -> JsonDict:
    return _load_phase3_m05_fixtures()


def _q(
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


def _req(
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
