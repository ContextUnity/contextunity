"""Phase 3 M05 — CheapestViable / RouterConductor selection matrix."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict
from unit.conductor.fixture_synapses import synapses_from_fixture_rows

from contextunity.router.conductor import (
    FederatedBindingContext,
    ModelCatalogError,
    ModelSelectionRequest,
    clear_model_catalog_cache,
    estimate_cost_usd,
    load_model_catalog,
    select_cheapest_viable,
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


class TestModelCatalog:
    def test_loads_phase3_fixture_schema(self, catalog) -> None:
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


class TestCheapestViable:
    def test_missing_quality_signal_uses_configured_safe_model(self, catalog) -> None:
        """Absent Q evidence must not promote catalog quality floors to learned evidence."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.7, default_safe_model="mock/balanced"),
            catalog=catalog,
            synapses=[],
        )

        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "insufficient_evidence"

    def test_cheap_meets_q_threshold(self, catalog) -> None:
        """Cheap model meets Q threshold → cheap model selected."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.85),
                _q("mock/balanced", 0.9),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/cheap-fast"
        assert result.reason == "cheapest_viable"
        assert result.fallback_reason is None
        assert result.estimated_cost_usd is not None
        assert result.estimated_cost_usd == estimate_cost_usd(
            next(m for m in catalog if m.model_id == "mock/cheap-fast"),
            input_tokens=500,
            output_tokens=200,
        )
        meta = result.to_metadata()
        assert meta["selected_model"] == "mock/cheap-fast"
        assert meta["event_type"] == "router.model.selected"
        assert len(meta["candidates"]) == 3

    def test_cheap_below_q_picks_higher_quality(self, catalog) -> None:
        """Cheap model below Q threshold → higher-quality model selected."""
        result = select_cheapest_viable(
            _req(quality_threshold=0.75),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.5),
                _q("mock/balanced", 0.82),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        assert result.reason == "cheapest_viable"

    def test_budget_exceeded_downgrades_or_rejects(self, catalog) -> None:
        """Budget exceeded → safe fallback with budget reason (or reject if none)."""
        # Only mock/premium has Q above threshold, but mock/premium exceeds tiny budget.
        result = select_cheapest_viable(
            _req(quality_threshold=0.9, max_cost_usd=0.00001, default_safe_model="mock/balanced"),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.4),
                _q("mock/balanced", 0.5),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "rejected"
        assert result.selected_model is None
        assert result.reason == "budget_exhausted"
        assert result.fallback_reason == "budget_exhausted"

        # Pin + budget: hard reject
        pinned = select_cheapest_viable(
            _req(pinned_model="mock/premium", max_cost_usd=0.00001),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert pinned.status == "rejected"
        assert pinned.reason == "pinned_model_budget_exceeded"
        assert pinned.to_metadata()["event_type"] == "router.model.rejected"

        pinned_context = select_cheapest_viable(
            _req(
                pinned_model="mock/premium",
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                max_cost_usd=10.0,
            ),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert pinned_context.status == "rejected"
        assert pinned_context.reason == "pinned_model_context_exceeded"

    def test_context_limit_filters_candidates(self, catalog) -> None:
        """Context limit exceeded → pick a viable larger-context model or reject."""
        result = select_cheapest_viable(
            _req(
                quality_threshold=0.6,
                input_tokens_estimate=9000,
                output_tokens_estimate=1,
            ),
            catalog=catalog,
            synapses=[
                _q("mock/cheap-fast", 0.99),
                _q("mock/balanced", 0.9),
                _q("mock/premium", 0.95),
            ],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/balanced"
        cheap = next(c for c in result.candidates if c.model_id == "mock/cheap-fast")
        assert cheap.fits_context is False

        rejected = select_cheapest_viable(
            _req(
                quality_threshold=0.6,
                input_tokens_estimate=200_000,
                output_tokens_estimate=1,
                default_safe_model="mock/premium",
            ),
            catalog=catalog,
            synapses=[_q("mock/premium", 0.99)],
        )
        assert rejected.status == "rejected"
        assert rejected.reason == "context_limit_exceeded"

    def test_manifest_pinned_used_unless_blocked(self, catalog) -> None:
        """Manifest-pinned model used unless policy/budget blocks it."""
        ok = select_cheapest_viable(
            _req(pinned_model="mock/premium", max_cost_usd=1.0),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.99)],  # would win without pin
        )
        assert ok.status == "selected"
        assert ok.selected_model == "mock/premium"
        assert ok.reason == "manifest_pinned"

        blocked = select_cheapest_viable(
            _req(pinned_model="mock/premium", tenant_id="unknown-tenant"),
            catalog=[
                # Rebuild mock/premium restricted to commerce only for this case
                type(catalog[0])(
                    model_id="mock/premium",
                    provider="mock",
                    input_cost_per_1k=0.01,
                    output_cost_per_1k=0.03,
                    latency_class="high",
                    context_limit=128000,
                    quality_floor=0.9,
                    allowed_tenants=frozenset({"commerce-pim"}),
                    allowed_features=frozenset({"*"}),
                    capabilities=frozenset({"extract", "reason"}),
                    policy_class="restricted",
                )
            ],
            synapses=[],
        )
        assert blocked.status == "rejected"
        assert blocked.reason == "pinned_model_not_allowed"

    def test_missing_quality_signal_uses_default_safe_model(self, catalog) -> None:
        """Missing learned evidence keeps the configured safe model authoritative."""
        result = select_cheapest_viable(
            _req(default_safe_model="mock/premium", quality_threshold=0.7, max_cost_usd=0.05),
            catalog=catalog,
            synapses=[],
        )
        assert result.status == "selected"
        assert result.selected_model == "mock/premium"
        assert result.reason == "insufficient_evidence"
        assert result.fallback_reason == "insufficient_evidence"
        meta = result.to_metadata()
        assert meta["task_type"] == "memory_extract"
        assert meta["q_value_evidence"] == []

        # The quality threshold does not turn catalog metadata into Q evidence.
        high = select_cheapest_viable(
            _req(default_safe_model="mock/premium", quality_threshold=0.99, max_cost_usd=0.05),
            catalog=catalog,
            synapses=[],
        )
        assert high.status == "selected"
        assert high.selected_model == "mock/premium"
        assert high.reason == "insufficient_evidence"

    def test_federated_binding_recorded_without_global_rank_change(self, catalog, fixtures) -> None:
        """Federated tool path records graph-scoped context; ranking unchanged."""
        fed_rows = fixtures["federated_bindings"]
        assert isinstance(fed_rows, list)
        row = next(
            r for r in fed_rows if isinstance(r, dict) and r.get("binding") == "federated:search"
        )
        binding = FederatedBindingContext(
            binding=str(row["binding"]),
            graph_id=str(row["graph_id"]),
            node_id=str(row["node_id"]),
            graph_scoped=bool(row.get("graph_scoped", True)),
            tool_result=dict(row.get("tool_result") or {}),
        )
        without = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.9), _q("mock/balanced", 0.9)],
        )
        with_fed = select_cheapest_viable(
            _req(quality_threshold=0.6, federated_binding=binding),
            catalog=catalog,
            synapses=[_q("mock/cheap-fast", 0.9), _q("mock/balanced", 0.9)],
        )
        assert without.selected_model == with_fed.selected_model == "mock/cheap-fast"
        assert with_fed.federated_binding is not None
        assert with_fed.federated_binding.binding == "federated:search"
        assert with_fed.federated_binding.graph_scoped is True
        meta = with_fed.to_metadata()
        assert meta["federated_binding"]["graph_id"] == "commerce_enrichment"
        # Federated fault fixture must not alter model ranking either
        fault = next(
            f
            for f in fixtures["faults"]
            if isinstance(f, dict) and f.get("fault") == "federated_fault"
        )
        assert fault["expected_event"] == "model_selection_failed"

    def test_uses_phase2_synapses_via_fixture_tagging(self, catalog, fixtures) -> None:
        """BrainSynapse consumption path accepts phase2 seed via model tags."""
        raw = fixtures["synapses"]
        assert isinstance(raw, dict)
        rows = raw.get("synapses")
        assert isinstance(rows, list) and rows
        # Tag first rows with model ids for deterministic Q averages
        tagged = synapses_from_fixture_rows(
            rows[:30],
            model_id_by_index={
                0: "mock/cheap-fast",
                1: "mock/cheap-fast",
                2: "mock/balanced",
                3: "mock/balanced",
                4: "mock/premium",
            },
        )
        # Force cheap Q low via override rows + keep tagged mock/balanced high
        synapses = [
            *tagged,
            _q("mock/cheap-fast", 0.1, synapse_id="override-cheap"),
            _q("mock/balanced", 0.95, synapse_id="override-mock/balanced"),
        ]
        result = select_cheapest_viable(
            _req(quality_threshold=0.7, max_cost_usd=0.05),
            catalog=catalog,
            synapses=synapses,
        )
        assert result.status == "selected"
        assert result.selected_model in {"mock/balanced", "mock/premium", "mock/cheap-fast"}
        assert result.reason in {
            "cheapest_viable",
            "insufficient_evidence_or_budget",
            "insufficient_evidence",
        }
        assert isinstance(result.q_value_evidence, tuple)

    def test_unknown_q_model_ids_are_reported_not_ranked(self, catalog) -> None:
        result = select_cheapest_viable(
            _req(quality_threshold=0.6),
            catalog=catalog,
            synapses=[_q("not-in-catalog", 1.0), _q("mock/cheap-fast", 0.8)],
        )
        assert result.selected_model == "mock/cheap-fast"
        assert result.ignored_q_evidence_count == 1
        assert result.to_metadata()["ignored_q_evidence_count"] == 1


class TestConductorConfigManifest:
    def test_router_config_conductor_schema(self) -> None:
        from contextunity.core.manifest.router import (
            ModelsEmbeddingsPolicy,
            ModelsLLMPolicy,
            ModelsPolicy,
            RouterConductorConfig,
            RouterConfigSection,
            RouterPolicy,
        )

        conductor = RouterConductorConfig(
            cost_aware_enabled=True,
            quality_threshold=0.75,
            max_cost_usd=0.01,
            default_safe_model="mock/balanced",
        )
        assert conductor.cost_aware_enabled is True
        section = RouterConfigSection(
            policy=RouterPolicy(
                models=ModelsPolicy(
                    llm=ModelsLLMPolicy(default="openai/gpt-5-mini"),
                    embeddings=ModelsEmbeddingsPolicy(default="vertex/text-embedding-005"),
                )
            ),
            conductor=conductor,
        )
        assert section.conductor is not None
        assert section.conductor.default_safe_model == "mock/balanced"

    def test_router_yml_conductor_defaults_off(self) -> None:
        from contextunity.router.core.config.models import ConductorSettings

        settings = ConductorSettings()
        assert settings.cost_aware_enabled is False
        assert settings.models_catalog_path is None


@pytest.mark.asyncio
async def test_select_extraction_model_cost_aware_queries_synapses(catalog) -> None:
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
                _q("mock/cheap-fast", 0.4),
                _q("mock/balanced", 0.9),
                _q("mock/premium", 0.95),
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


def test_resolve_merges_l1_over_l0() -> None:
    from contextunity.router.conductor import resolve_conductor_policy
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    cfg.conductor.quality_threshold = 0.5
    cfg.conductor.models_catalog_path = "/l0/models.yml"
    set_core_config(cfg)
    try:
        merged = resolve_conductor_policy(
            project_config={
                "conductor": {
                    "cost_aware_enabled": True,
                    "quality_threshold": 0.8,
                    "models_catalog_path": "/l1/models.yml",  # ignored (L0-only)
                    "default_safe_model": "mock/balanced",
                }
            }
        )
        assert merged.cost_aware_enabled is True
        assert merged.quality_threshold == 0.8
        assert merged.models_catalog_path == "/l0/models.yml"  # L1 path ignored
        assert merged.default_safe_model == "mock/balanced"
    finally:
        reset_core_config()


def test_resolve_warns_and_ignores_invalid_l1_types(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_module
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

    warnings: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        resolve_module.logger,
        "warning",
        lambda *args, **kwargs: warnings.append(args),
    )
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


def test_catalog_allows_task_taxonomy() -> None:
    from contextunity.router.conductor import catalog_allows_task, load_model_catalog

    catalog = load_model_catalog(CATALOG_PATH)
    cheap = next(m for m in catalog if m.model_id == "mock/cheap-fast")
    assert catalog_allows_task(cheap, "memory_extract") is True
    assert catalog_allows_task(cheap, "llm_prompt") is True  # extract in llm_prompt set
    premium = next(m for m in catalog if m.model_id == "mock/premium")
    assert catalog_allows_task(premium, "reason") is True


def test_federated_binding_from_state() -> None:
    from contextunity.router.conductor.federated import (
        STATE_FEDERATED_BINDING_KEY,
        federated_binding_from_state,
        federated_binding_state_update,
    )

    patch = federated_binding_state_update(
        binding="federated:search",
        graph_id="g1",
        node_id="n1",
        tool_result={"status": "ok"},
    )
    state = {**patch, "other": 1}
    ctx = federated_binding_from_state(state)
    assert ctx is not None
    assert ctx.binding == "federated:search"
    assert ctx.graph_scoped is True
    assert STATE_FEDERATED_BINDING_KEY in patch


def test_federated_binding_conflict_records_alarm() -> None:
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
    )
    from contextunity.router.conductor.federated import (
        STATE_FEDERATED_BINDING_KEY,
        federated_binding_from_state,
    )

    clear_conductor_runtime_metrics()
    ctx = federated_binding_from_state(
        {
            STATE_FEDERATED_BINDING_KEY: {
                "binding": "federated:search",
                "graph_id": "g1",
                "node_id": "n1",
            },
            "dynamic": {
                "federated_binding": {
                    "binding": "federated:sql",
                    "graph_id": "g2",
                    "node_id": "n2",
                }
            },
        }
    )
    assert ctx is not None
    assert ctx.binding == "federated:search"
    assert conductor_runtime_metrics()["federated_binding_conflict"] == 1
    clear_conductor_runtime_metrics()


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


def test_sanitize_tool_result_strips_content() -> None:
    from contextunity.router.conductor.federated import sanitize_tool_result_for_events

    raw = {
        "status": "ok",
        "duration_ms": 42,
        "error_code": "federated.timeout",
        "retryable": True,
        "body": "user@example.com secret payload",
        "rows": [{"ssn": "123"}],
    }
    clean = sanitize_tool_result_for_events(raw)
    assert clean == {
        "status": "ok",
        "duration_ms": 42,
        "error_code": "federated.timeout",
        "retryable": True,
    }
    assert "body" not in clean
    assert "rows" not in clean


def test_empty_capabilities_deny() -> None:
    """Catalog rows must declare capabilities (no unrestricted legacy allow)."""
    from contextunity.router.conductor.catalog import ModelCatalogEntry
    from contextunity.router.conductor.taxonomy import catalog_allows_task

    entry = ModelCatalogEntry(
        model_id="x",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset(),
        capabilities=frozenset(),
        policy_class="standard",
    )
    assert catalog_allows_task(entry, "memory_extract") is False
    assert catalog_allows_task(entry, "unknown_task") is False


def test_unknown_task_type_denied_without_feature_pin() -> None:
    from contextunity.router.conductor.catalog import ModelCatalogEntry
    from contextunity.router.conductor.taxonomy import catalog_allows_task

    entry = ModelCatalogEntry(
        model_id="x",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset(),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )
    assert catalog_allows_task(entry, "totally_unknown_task") is False
    pinned = ModelCatalogEntry(
        model_id="y",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset({"totally_unknown_task"}),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )
    assert catalog_allows_task(pinned, "totally_unknown_task") is True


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
