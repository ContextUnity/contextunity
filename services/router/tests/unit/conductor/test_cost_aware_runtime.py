"""Runtime and configuration tests for cost-aware conductor selection."""

from __future__ import annotations

import pytest

from contextunity.router.conductor import ModelCatalogEntry
from contextunity.router.modules.models.pricing import get_default_model

from .cost_aware_selection_support import CATALOG_PATH, q_evidence
from .cost_aware_selection_support import (
    catalog as catalog,
)
from .cost_aware_selection_support import (
    reset_catalog_and_config as reset_catalog_and_config,
)


class TestConductorConfigManifest:
    def test_router_config_conductor_schema(self) -> None:
        from contextunity.core.manifest.router import (
            ModelsEmbeddingsPolicy,
            ModelsLLMPolicy,
            ModelsPolicy,
            RouterConductorConfig,
            RouterConfigSection,
        )

        conductor = RouterConductorConfig(
            cost_aware_enabled=True,
            quality_threshold=0.75,
            max_cost_usd=0.01,
            default_safe_model="mock/balanced",
        )
        assert conductor.cost_aware_enabled is True
        section = RouterConfigSection(
            models=ModelsPolicy(
                llm=ModelsLLMPolicy(default=get_default_model()),
                embeddings=ModelsEmbeddingsPolicy(default="vertex/text-embedding-005"),
            ),
            allowed_tools=["brain_search"],
            prompts_ref="router/prompts/",
            conductor=conductor,
        )
        assert section.allowed_tools == ["brain_search"]
        assert section.prompts_ref == "router/prompts/"
        assert section.conductor is not None
        assert section.conductor.default_safe_model == "mock/balanced"

    def test_router_yml_conductor_defaults_off(self) -> None:
        from contextunity.router.core.config.models import ConductorSettings

        settings = ConductorSettings()
        assert settings.cost_aware_enabled is False
        assert settings.models_catalog_path is None


@pytest.mark.asyncio
async def test_select_extraction_model_cost_aware_queries_synapses(
    catalog: list[ModelCatalogEntry],
) -> None:
    """When conductor is on, extract selection uses catalog + query_synapses Q."""
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
    from contextunity.router.cortex.memory.auto_extract import (
        ResolvedAutoExtractPolicy,
        select_extraction_model,
    )

    class _Brain:
        def __init__(self) -> None:
            self.calls = 0

        async def query_synapses(self, **kwargs: object) -> list[dict[str, object]]:
            self.calls += 1
            assert kwargs.get("action_type") == "memory_extract"
            assert kwargs.get("scope_path") == "acme_backend.auto_extract"
            assert kwargs.get("min_q") == 0.0
            return [
                q_evidence("mock/cheap-fast", 0.4),
                q_evidence("mock/balanced", 0.9),
                q_evidence("mock/premium", 0.95),
            ]

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    cfg.conductor.quality_threshold = 0.75
    cfg.conductor.max_cost_usd = 0.05
    cfg.conductor.default_safe_model = "mock/balanced"
    set_core_config(cfg)
    try:
        brain = _Brain()
        policy = ResolvedAutoExtractPolicy(
            enabled=True,
            graph_completion_enabled=True,
            graph_completion_hash_dedup=True,
            user_message_enabled=False,
            user_message_cooldown_seconds=0,
            min_messages=4,
            max_facts_per_extraction=5,
            max_cost_usd=0.05,
            confidence_threshold=0.65,
            extraction_model="mock/cheap-fast",
            coordination_lease_seconds=300,
        )
        model_id, result = await select_extraction_model(
            tenant_id="acme_backend",
            policy=policy,
            brain_client=brain,
        )
        assert brain.calls == 1
        assert model_id == "mock/balanced"
        assert result is not None
        assert result.reason == "cheapest_viable"
        assert result.task_type == "memory_extract"
        meta = result.to_metadata()
        assert meta["task_type"] == "memory_extract"
        assert meta["selected_model"] == "mock/balanced"
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_select_extraction_model_off_uses_static() -> None:
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
    from contextunity.router.cortex.memory.auto_extract import (
        ResolvedAutoExtractPolicy,
        select_extraction_model,
    )

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    set_core_config(cfg)
    try:
        policy = ResolvedAutoExtractPolicy(
            enabled=True,
            graph_completion_enabled=True,
            graph_completion_hash_dedup=True,
            user_message_enabled=False,
            user_message_cooldown_seconds=0,
            min_messages=4,
            max_facts_per_extraction=5,
            max_cost_usd=0.05,
            confidence_threshold=0.65,
            extraction_model="mock/cheap-fast",
            coordination_lease_seconds=300,
        )
        model_id, result = await select_extraction_model(
            tenant_id="acme_backend",
            policy=policy,
            brain_client=None,
        )
        assert model_id == "mock/cheap-fast"
        assert result is not None
        assert result.reason == "manifest_pinned"
    finally:
        reset_core_config()


def test_resolve_merges_c1_over_c0() -> None:
    from contextunity.router.conductor import resolve_conductor_policy
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    cfg.conductor.quality_threshold = 0.5
    cfg.conductor.models_catalog_path = "/c0/models.yml"
    set_core_config(cfg)
    try:
        merged = resolve_conductor_policy(
            project_config={
                "conductor": {
                    "cost_aware_enabled": True,
                    "quality_threshold": 0.8,
                    "models_catalog_path": "/c1/models.yml",  # ignored (C0-only)
                    "default_safe_model": "mock/balanced",
                }
            }
        )
        assert merged.cost_aware_enabled is True
        assert merged.quality_threshold == 0.8
        assert merged.models_catalog_path == "/c0/models.yml"  # C1 path ignored
        assert merged.default_safe_model == "mock/balanced"
    finally:
        reset_core_config()


def test_registered_model_pin_is_projected_from_direct_manifest_domain() -> None:
    from contextunity.core.manifest import ArtifactGenerator, ContextUnityProject
    from contextunity.core.narrowing import as_json_dict

    from contextunity.router.conductor import resolve_conductor_policy
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
    from contextunity.router.cortex.types import RegisteredProjectConfig

    manifest = ContextUnityProject.model_validate(
        {
            "apiVersion": "contextunity/v1alpha8",
            "kind": "ContextUnityProject",
            "project": {"id": "tenant_a", "name": "Tenant A"},
            "services": {"router": {"enabled": True}},
            "router": {
                "graph": {"main": {"template": "yaml:retrieval_augmented"}},
                "config": {
                    "models": {
                        "llm": {
                            "default": get_default_model(),
                            "pinned_model": "mock/premium",
                        }
                    }
                },
            },
        }
    )
    bundle = ArtifactGenerator(manifest).generate_router_registration_bundle()
    policy = as_json_dict(bundle.policy)
    registered_config: RegisteredProjectConfig = {"policy": policy, "graph": {}}

    set_core_config(RouterConfig())
    try:
        resolved = resolve_conductor_policy(project_config=registered_config)
        assert resolved.pinned_model == "mock/premium"
    finally:
        reset_core_config()


def test_resolve_warns_and_ignores_invalid_c1_types(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_module
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    warnings: list[tuple[object, ...]] = []

    def record_warning(*args: object, **kwargs: object) -> None:
        _ = kwargs
        warnings.append(args)

    monkeypatch.setattr(resolve_module.logger, "warning", record_warning)
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    cfg.conductor.quality_threshold = 0.5
    cfg.conductor.max_cost_usd = 0.5
    set_core_config(cfg)
    try:
        merged = resolve_module.resolve_conductor_policy(
            project_config={
                "conductor": {
                    "cost_aware_enabled": "true",
                    "quality_threshold": "0.42",
                    "max_cost_usd": "0.05",
                }
            }
        )
        assert merged.cost_aware_enabled is False
        assert merged.quality_threshold == 0.5
        assert merged.max_cost_usd == 0.5
        assert len(warnings) == 3
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_select_model_runtime_emits_cost_aware_disabled() -> None:
    from contextunity.router.conductor import select_model_runtime
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    set_core_config(cfg)
    try:
        model, result, pol = await select_model_runtime(
            tenant_id="acme_backend",
            task_type="memory_extract",
            node_role="worker",
            default_safe_model="mock/cheap-fast",
        )
        assert pol.cost_aware_enabled is False
        assert model == "mock/cheap-fast"
        assert result is not None
        assert result.reason == "cost_aware_disabled"
        assert result.to_metadata()["reason"] == "cost_aware_disabled"
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_select_model_runtime_catalog_missing_rejects_without_fallback() -> None:
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
        select_model_runtime,
    )
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = "/nonexistent/cat.yml"
    clear_conductor_runtime_metrics()
    set_core_config(cfg)
    try:
        model, result, pol = await select_model_runtime(
            tenant_id="acme_backend",
            task_type="memory_extract",
            node_role="worker",
        )
        assert pol.cost_aware_enabled is True
        assert model is None
        assert result is not None
        assert result.status == "rejected"
        assert result.reason == "catalog_missing"
        assert result.to_metadata()["event_type"] == "router.model.rejected"
        assert conductor_runtime_metrics()["catalog_missing"] == 1
    finally:
        clear_conductor_runtime_metrics()
        reset_core_config()


@pytest.mark.asyncio
async def test_select_model_runtime_query_synapses_failure_records_alarm() -> None:
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
        select_model_runtime,
    )
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    class _BrokenBrain:
        async def query_synapses(self, **kwargs: object) -> list[dict[str, object]]:
            raise RuntimeError("brain down")

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    cfg.conductor.quality_threshold = 0.7
    clear_conductor_runtime_metrics()
    set_core_config(cfg)
    try:
        model, result, _pol = await select_model_runtime(
            tenant_id="acme_backend",
            task_type="memory_extract",
            node_role="worker",
            brain_client=_BrokenBrain(),
            default_safe_model="mock/balanced",
        )
        assert model == "mock/balanced"
        assert result is not None
        assert result.reason == "insufficient_evidence"
        assert conductor_runtime_metrics()["query_synapses_failed"] == 1
    finally:
        clear_conductor_runtime_metrics()
        reset_core_config()


pytestmark = pytest.mark.ordinary
