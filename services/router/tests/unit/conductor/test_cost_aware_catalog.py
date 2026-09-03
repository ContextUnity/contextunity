"""Model-catalog tests for cost-aware conductor selection."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.router.conductor import (
    ModelCatalogEntry,
    ModelCatalogError,
    clear_model_catalog_cache,
    load_model_catalog,
)

from .cost_aware_selection_support import (
    catalog as catalog,
)
from .cost_aware_selection_support import (
    reset_catalog_and_config as reset_catalog_and_config,
)


class TestModelCatalog:
    def test_loads_phase3_fixture_schema(self, catalog: list[ModelCatalogEntry]) -> None:
        ids = {m.model_id for m in catalog}
        assert ids == {"mock/cheap-fast", "mock/balanced", "mock/premium"}
        cheap = next(m for m in catalog if m.model_id == "mock/cheap-fast")
        assert cheap.provider == "mock"
        assert cheap.latency_class == "low"
        assert cheap.context_limit == 8000
        assert "extract" in cheap.capabilities
        assert cheap.policy_class == "standard"

    def test_rejects_unsupported_version(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
        clear_model_catalog_cache()
        path = tmp_path / "models.yml"
        path.write_text(
            "version: 99\nmodels:\n"
            "  - id: x\n    provider: mock\n    input_cost_per_1k: 0.1\n"
            "    output_cost_per_1k: 0.1\n    latency_class: low\n"
            "    context_limit: 1000\n    quality_floor: 0.5\n"
            "    allowed_tenants: ['*']\n    allowed_features: ['*']\n"
            "    capabilities: [extract]\n    policy_class: standard\n"
        )
        with pytest.raises(ModelCatalogError, match="unsupported"):
            load_model_catalog(path)

    def test_rejects_invalid_model_rows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
        clear_model_catalog_cache()
        path = tmp_path / "models.yml"
        path.write_text(
            "version: 1\n"
            "models:\n"
            "  - id: bad\n"
            "    provider: mock\n"
            "    input_cost_per_1k: -0.001\n"
            "    output_cost_per_1k: 0.001\n"
            "    latency_class: turbo\n"
            "    context_limit: 1000\n"
            "    quality_floor: 1.2\n"
            "    allowed_tenants: ['*']\n"
            "    allowed_features: ['*']\n"
            "    capabilities: [extract]\n"
            "    policy_class: standard\n"
        )
        with pytest.raises(ModelCatalogError):
            load_model_catalog(path)

    def test_cache_invalidates_on_mtime(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
        clear_model_catalog_cache()
        path = tmp_path / "models.yml"
        path.write_text(
            "version: 1\n"
            "models:\n"
            "  - id: mock/only-a\n"
            "    provider: mock\n"
            "    input_cost_per_1k: 0.001\n"
            "    output_cost_per_1k: 0.001\n"
            "    latency_class: low\n"
            "    context_limit: 1000\n"
            "    quality_floor: 0.5\n"
            "    allowed_tenants: ['*']\n"
            "    allowed_features: ['*']\n"
            "    capabilities: [extract]\n"
            "    policy_class: standard\n"
        )
        first = load_model_catalog(path)
        assert [m.model_id for m in first] == ["mock/only-a"]
        path.write_text(
            "version: 1\n"
            "models:\n"
            "  - id: mock/only-b\n"
            "    provider: mock\n"
            "    input_cost_per_1k: 0.001\n"
            "    output_cost_per_1k: 0.001\n"
            "    latency_class: low\n"
            "    context_limit: 1000\n"
            "    quality_floor: 0.5\n"
            "    allowed_tenants: ['*']\n"
            "    allowed_features: ['*']\n"
            "    capabilities: [extract]\n"
            "    policy_class: standard\n"
        )
        # Ensure mtime changes on coarse FS clocks
        import os
        import time

        os.utime(path, (time.time() + 2, time.time() + 2))
        second = load_model_catalog(path)
        assert [m.model_id for m in second] == ["mock/only-b"]


def test_catalog_rejects_oversized_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.router.conductor.catalog import (
        MAX_CATALOG_BYTES,
        ModelCatalogError,
        load_model_catalog,
    )

    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
    clear_model_catalog_cache()
    path = tmp_path / "models.yml"
    path.write_bytes(b"x" * (MAX_CATALOG_BYTES + 1))
    with pytest.raises(ModelCatalogError, match="max size"):
        load_model_catalog(path)


def test_catalog_rejects_path_outside_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.router.conductor.catalog import ModelCatalogError, load_model_catalog

    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(allowed.resolve()))
    clear_model_catalog_cache()
    path = outside / "models.yml"
    path.write_text(
        "version: 1\nmodels:\n  - id: a\n    provider: mock\n    input_cost_per_1k: 0.1\n"
        "    output_cost_per_1k: 0.1\n    latency_class: low\n    context_limit: 1000\n"
        "    quality_floor: 0.5\n    allowed_tenants: ['*']\n    allowed_features: ['*']\n"
        "    capabilities: [extract]\n    policy_class: standard\n"
    )
    with pytest.raises(ModelCatalogError, match="outside allowed"):
        load_model_catalog(path)


def test_ensure_conductor_catalog_ready_requires_path() -> None:
    from contextunity.router.conductor import ensure_conductor_catalog_ready
    from contextunity.router.conductor.catalog import ModelCatalogError

    ensure_conductor_catalog_ready(cost_aware_enabled=False, models_catalog_path=None)
    with pytest.raises(ModelCatalogError, match="requires conductor.models_catalog_path"):
        ensure_conductor_catalog_ready(cost_aware_enabled=True, models_catalog_path=None)


def test_empty_catalog_roots_reject_all_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Env-only allowlist: unset/empty roots → fail closed."""
    from contextunity.router.conductor.catalog import (
        ModelCatalogError,
        catalog_allowed_roots,
        load_model_catalog,
    )

    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", "")
    clear_model_catalog_cache()
    assert catalog_allowed_roots() == ()
    path = tmp_path / "models.yml"
    path.write_text(
        "version: 1\nmodels:\n  - id: a\n    provider: mock\n    input_cost_per_1k: 0.1\n"
        "    output_cost_per_1k: 0.1\n    latency_class: low\n    context_limit: 1000\n"
        "    quality_floor: 0.5\n    allowed_tenants: ['*']\n    allowed_features: ['*']\n"
        "    capabilities: [extract]\n    policy_class: standard\n"
    )
    with pytest.raises(ModelCatalogError, match="outside allowed"):
        load_model_catalog(path)


pytestmark = pytest.mark.ordinary
